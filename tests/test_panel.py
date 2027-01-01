import asyncio
import importlib.util
import json
import re
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from xiaohui.guard import BackgroundGuard
from xiaohui.lore_db import StrinovaLoreDB
from xiaohui.memory import GroupMemoryStore
from xiaohui.observatory import PLUGIN, Observatory
from xiaohui.panel import Panel
from xiaohui.review import ReviewStore

ROOT = Path(__file__).resolve().parents[1]
LORE = ROOT / "data" / "strinova_lore.sqlite3"
A, B, C = "demo:GroupMessage:A", "demo:GroupMessage:B", "demo:GroupMessage:C"


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.memory = GroupMemoryStore(self.dir / "memory.db")
        self.cfg = {
            "enable_review": True,
            "review_groups": ["A", "B"],
            "reviewers": ["alice"],
        }
        self.plugin = NS(
            data_dir=self.dir,
            cfg=self.cfg,
            metrics=Observatory(),
            memory=self.memory,
            lore_db=StrinovaLoreDB(LORE),
            journal=NS(store=ReviewStore(self.dir, self.cfg, self.memory)),
            social=NS(
                rooms={},
                window_seconds=90,
                window_turns=2,
                planner=NS(mode="llm", ready=True, provider="judge"),
            ),
            mode_overrides={},
            search_resting={},
            search_stats=defaultdict(Counter),
            picture_stats={},
            reply_usage=defaultdict(Counter),
            context=NS(
                get_current_chat_provider_id=AsyncMock(return_value="main"),
                get_config=lambda umo=None: {
                    "provider_ltm_settings": {"image_caption_provider_id": "eyes"}
                },
            ),
        )
        self.panel = Panel(self.plugin)

    @property
    def store(self):
        return self.plugin.journal.store

    def log(self, group, text="看到了吗", **kw):
        row = {
            "at": time.time(),
            "text": text,
            "stage": "旁听",
            "nickname": "小智",
            "reason": "内容不足",
            "kind": "silent",
            **kw,
        }
        self.store.capture("demo:GroupMessage:" + group, group, "群" + group, row)
        return row

    def room(self, group):
        rooms = self.store.handle("alice", {"action": "groups"})["groups"]
        return next(r["id"] for r in rooms if r["label"].startswith("群" + group))

    def boot(self, user="alice"):
        data = asyncio.run(self.panel.boot(user))
        self.assertTrue(data["ok"])
        return data

    def ask(self, route, action, user="alice", **body):
        return route(user, dict(action=action, **body))

    def ok(self, route, action, **body):
        data = self.ask(route, action, **body)
        self.assertTrue(data["ok"], data)
        return data

    def learn(self, umo, sender, nickname, lines, notes=(), glossary=()):
        for line in lines:
            self.memory.record_message(umo, sender, nickname, line)
        batch = self.memory.fetch_unsummarized_batch(umo)
        self.memory.commit_digest(
            umo,
            batch[-1]["id"],
            len(batch),
            f"{nickname}聊了几句",
            [
                {"sender_id": sender, "nickname": nickname, "kind": kind, "note": note}
                for kind, note in notes
            ],
            glossary=list(glossary),
        )

    def test_boot_joins_counters_with_review_rooms_for_reviewers_only(self):
        self.plugin.metrics.record(C, "observed")
        self.plugin.metrics.record(A, "observed")
        self.log("A")
        self.log("B")
        self.plugin.social.rooms[A] = NS(quiet_until=time.monotonic() + 600)
        self.plugin.mode_overrides[A] = "lore"
        self.learn(A, "20001", "阿橘", ["今晚排位吗"], [("preference", "喜欢用星绘")])

        data = self.boot()
        self.assertEqual([g["label"] for g in data["snapshot"]["groups"]], ["群 1", "群 2"])
        rooms = {r["label"]: r for r in data["rooms"]}
        # Counters are numbered by arrival. A stored room that was not heard yet has no number.
        self.assertEqual(list(rooms), ["群 1", "群 2", ""])
        self.assertEqual(rooms["群 1"]["room"], "")
        self.assertEqual(rooms["群 1"]["name"], "")
        self.assertEqual([r["tail"] for r in data["rooms"]], ["C", "A", "B"])
        self.assertEqual(rooms["群 2"]["room"], self.room("A"))
        self.assertEqual(rooms["群 2"]["name"], "群A")
        self.assertEqual(rooms[""]["room"], self.room("B"))
        self.assertEqual(rooms["群 2"]["records"], 1)
        self.assertGreater(rooms["群 2"]["quiet_left"], 500)
        self.assertEqual(rooms["群 2"]["override"], "lore")
        self.assertEqual(rooms["群 2"]["chat"], "main")
        self.assertEqual(rooms["群 2"]["vision"], "eyes")
        self.assertEqual(
            rooms["群 2"]["memory"],
            {"messages": 1, "digests": 1, "profiles": 1, "glossary": 0, "members": 1,
             "legacy_members": 0, "legacy_facts": 0},
        )
        self.assertEqual(data["window"], {"seconds": 90, "turns": 2})
        self.assertEqual(data["planner"], {"mode": "llm", "ready": True, "id": "judge"})
        self.assertEqual(
            data["review"], {"enabled": True, "permitted": True, "retention_days": 14}
        )
        self.assertTrue(data["snapshot"]["review_enabled"])
        with closing(sqlite3.connect(LORE.as_uri() + "?mode=ro", uri=True)) as db:
            chunks = db.execute("SELECT COUNT(*) FROM lore_chunks").fetchone()[0]
        self.assertEqual(data["lore"]["chunks"], chunks)

        # Another dashboard account gets the same numbers, never a name, a room or a session.
        for user in ("bob", "api_key:alice", None):
            other = self.boot(user)
            self.assertFalse(other["review"]["permitted"])
            self.assertEqual([r["label"] for r in other["rooms"]], ["群 1", "群 2"])
            self.assertEqual({r["room"] + r["name"] for r in other["rooms"]}, {""})
            self.assertEqual(other["rooms"][1]["memory"]["members"], 1)
        for text in (json.dumps(data, ensure_ascii=False), json.dumps(other, ensure_ascii=False)):
            self.assertNotIn("GroupMessage", text)
            self.assertNotIn("20001", text)

    def test_boot_without_review_or_memory(self):
        self.cfg.update(enable_review=False, enable_group_memory=False)
        self.plugin.journal = NS(store=ReviewStore(self.dir / "off", self.cfg, None))
        self.plugin.metrics.record(A, "observed")
        self.plugin.context.get_current_chat_provider_id = AsyncMock(side_effect=RuntimeError)
        data = self.boot()
        self.assertEqual(
            data["review"], {"enabled": False, "permitted": False, "retention_days": 0}
        )
        self.assertFalse(data["memory_on"])
        self.assertEqual(
            [(r["label"], r["room"], r["memory"], r["chat"]) for r in data["rooms"]],
            [("群 1", "", None, "")],
        )
        self.assertFalse(self.ask(self.panel.counts, "counts", group="0" * 24)["ok"])
        self.assertFalse(self.ask(self.panel.memory, "members", group="0" * 24)["ok"])

    def test_resting_search_sources(self):
        self.cfg.update(enable_anysearch=True, search_sources=["web_search_tavily", "web_search_bing"])
        tools = {"web_search_tavily": NS(active=True), "web_search_bing": NS(active=True)}
        self.plugin.context.get_llm_tool_manager = lambda: NS(get_func=tools.get)
        self.plugin.search_resting["web_search_tavily"] = (time.monotonic() + 50, "rate_limit")
        self.plugin.search_resting["web_search_bing"] = (time.monotonic() - 5, "quota")
        first, second = self.boot()["sources"]
        self.assertEqual((first["label"], first["resting"]), ("Tavily", "被限流"))
        self.assertTrue(0 < first["left"] <= 50)
        self.assertEqual(second, {"label": "必应", "resting": "", "left": 0})

    def test_counts_split_silence_and_keep_the_review_boundary(self):
        self.log("A")
        self.log("A", stage="已撤销")
        self.log("A", stage="等待")
        self.log("A", kind="chime", stage="已发送", reply="来了")
        sent = self.log("A", kind="direct", stage="已发送", reply="在的")
        self.log("A", kind="direct", stage="待回复")
        self.log("B", kind="followup", stage="已发送", reply="嗯")
        key = self.room("A")
        self.store.handle(
            "alice",
            {
                "action": "save",
                "group": key,
                "id": sent["id"],
                "revision": 0,
                "decision_score": 5,
                "preferred": "在的",
                "approved": True,
            },
        )
        data = self.ok(self.panel.counts, "counts", group=key)
        self.assertEqual(
            data["counts"],
            {"all": 6, "chime": 1, "direct": 2, "followup": 0, "silent": 3, "near": 2, "idle": 1},
        )
        self.assertEqual(
            (data["spoke"], data["reviewed"], data["approved"], data["pending"]), (2, 1, 1, 5)
        )
        self.assertFalse(self.ask(self.panel.counts, "counts", user="bob", group=key)["ok"])

        # The two halves of `silent`, in the row shape of the review list.
        listed = self.store.handle("alice", {"action": "list", "group": key, "kind": "silent"})
        near = self.ok(self.panel.records, "records", group=key, kind="near")
        idle = self.ok(self.panel.records, "records", group=key, kind="idle")
        self.assertEqual((near["total"], idle["total"]), (2, 1))
        self.assertEqual({r["stage"] for r in near["items"]}, {"已撤销", "等待"})
        self.assertEqual(
            sorted(r["id"] for r in near["items"] + idle["items"]),
            sorted(r["id"] for r in listed["items"]),
        )
        self.assertEqual(set(near["items"][0]), set(listed["items"][0]))
        one = self.ok(self.panel.records, "records", group=key, kind="near", size=1, page=2)
        self.assertEqual((one["total"], len(one["items"])), (2, 1))
        self.assertNotEqual(one["items"][0]["id"], near["items"][0]["id"])
        self.assertEqual(
            self.ok(self.panel.records, "records", group=key, kind="near", q="没有这句话")["total"], 0
        )
        self.assertEqual(
            self.ok(self.panel.records, "records", group=key, kind="idle", status="reviewed")["total"], 0
        )
        for bad in ({"kind": "silent"}, {"kind": "near", "status": "x"}, {"kind": "near", "size": 0}):
            self.assertFalse(self.ask(self.panel.records, "records", group=key, **bad)["ok"])
        self.assertFalse(self.ask(self.panel.records, "records", user="bob", group=key, kind="near")["ok"])
        routed = asyncio.run(
            self.panel.panel("alice", {"action": "records", "group": key, "kind": "near"})
        )
        self.assertEqual(routed["total"], 2)
        # Anything past its keeping time is gone before either call can count or list it.
        for still in (
            lambda: self.ok(self.panel.counts, "counts", group=key)["counts"]["all"] == 6,
            lambda: self.ok(self.panel.records, "records", group=key, kind="near")["total"] == 2,
        ):
            old = self.log("A", stage="未发出")
            with self.store._db() as db:
                db.execute(
                    "UPDATE activities SET at=? WHERE id=?", (time.time() - 86400 * 15, old["id"])
                )
            self.assertTrue(still())
        for bad in ("f" * 24, "x", None, 7):
            self.assertFalse(self.ask(self.panel.counts, "counts", group=bad)["ok"])
        # A room dropped from review_groups closes here as well.
        self.cfg["review_groups"] = ["B"]
        self.plugin.journal = NS(store=ReviewStore(self.dir, self.cfg, self.memory))
        self.assertFalse(self.ask(self.panel.counts, "counts", group=key)["ok"])
        self.assertFalse(self.ask(self.panel.records, "records", group=key, kind="near")["ok"])
        self.assertFalse(self.ask(self.panel.memory, "members", group=key)["ok"])

    def test_summary_keeps_scores_of_withdrawn_drafts(self):
        drafted = self.log("A", stage="已撤销", draft="今晚我也来")
        key = self.room("A")
        idle = self.log("A")
        spoke = self.log("A", kind="chime", stage="已发送", reply="来了")
        self.log("B", stage="已撤销", draft="不会算进 A")
        for row, ds, rs in ((drafted, 3, 4), (idle, 5, 0), (spoke, 4, 5)):
            saved = self.store.handle(
                "alice",
                {"action": "save", "group": key, "id": row["id"], "revision": 0,
                 "decision_score": ds, "reply_score": rs},
            )
            self.assertTrue(saved["ok"], saved)

        # The review summary lumps both halves of `silent` together.
        lumped = self.store.handle("alice", {"action": "summary", "group": key})["items"]
        self.assertEqual({r["kind"] for r in lumped}, {"silent", "chime"})

        rows = {r["kind"]: r for r in self.ok(self.panel.summary, "summary", group=key)["items"]}
        self.assertEqual(set(rows), {"near", "idle", "chime"})
        self.assertEqual((rows["near"]["rn"], rows["near"]["response"]), (1, 4.0))
        self.assertEqual((rows["near"]["dn"], rows["near"]["decision"]), (1, 3.0))
        self.assertEqual((rows["idle"]["n"], rows["idle"]["rn"]), (1, 0))
        self.assertEqual(rows["chime"]["response"], 5.0)
        self.assertEqual(
            asyncio.run(self.panel.panel("alice", {"action": "summary", "group": key}))["items"],
            self.ok(self.panel.summary, "summary", group=key)["items"],
        )
        self.assertFalse(self.ask(self.panel.summary, "summary", user="bob", group=key)["ok"])
        self.assertFalse(self.ask(self.panel.summary, "summary", group="f" * 24)["ok"])

    def test_members_show_notes_without_accounts_and_forget_one(self):
        self.log("A")
        self.log("B")
        self.learn(
            A,
            "20001",
            "阿橘",
            ["今晚排位吗", "我一般打支援位"],
            [("preference", "喜欢用星绘"), ("trend", "这周在冲段位")],
        )
        self.learn(A, "20002", "白给大师", ["这把稳了", "稳了稳了", "又输了"])
        self.learn(B, "20003", "别的群的人", ["路过"], [("joke", "只在另一个群")])
        key = self.room("A")

        page = self.ok(self.panel.memory, "members", group=key, sort="most")
        self.assertEqual((page["total"], page["known"], page["noted"]), (2, 2, 1))
        self.assertEqual(
            [(m["nickname"], m["rank"], m["msg_count"]) for m in page["items"]],
            [("白给大师", 1, 3), ("阿橘", 2, 2)],
        )
        mine = page["items"][1]
        self.assertEqual(
            {(f["kind"], f["note"]) for f in mine["facts"]},
            {("preference", "喜欢用星绘"), ("trend", "这周在冲段位")},
        )
        self.assertIn("偏好：喜欢用星绘", mine["notes"])
        text = json.dumps(page, ensure_ascii=False)
        for secret in ("20001", "20002", "GroupMessage", "别的群"):
            self.assertNotIn(secret, text)

        found = self.ok(self.panel.memory, "members", group=key, q="冲段位", size=1)
        self.assertEqual((found["total"], found["items"][0]["nickname"]), (1, "阿橘"))
        second = self.ok(self.panel.memory, "members", group=key, sort="most", size=1, page=2)
        self.assertEqual(second["items"][0]["nickname"], "阿橘")
        self.assertFalse(self.ask(self.panel.memory, "members", group=key, sort="x")["ok"])
        self.assertFalse(self.ask(self.panel.memory, "members", group=key, size=500)["ok"])
        self.assertFalse(self.ask(self.panel.memory, "members", user="bob", group=key)["ok"])

        gone = next(f for f in mine["facts"] if f["kind"] == "trend")
        other = self.room("B")
        # A handle from this room opens nothing in another one, and a stale one fails closed.
        self.assertFalse(
            self.ask(self.panel.memory, "forget", group=other, member=mine["id"], fact=gone["id"])["ok"]
        )
        self.assertFalse(
            self.ask(self.panel.memory, "forget", group=key, member=mine["id"], fact="0" * 16)["ok"]
        )
        self.assertFalse(
            self.ask(self.panel.memory, "forget", user="bob", group=key, member=mine["id"], fact=gone["id"])["ok"]
        )
        self.ok(self.panel.memory, "forget", group=key, member=mine["id"], fact=gone["id"])
        after = self.ok(self.panel.memory, "members", group=key, q="阿橘")["items"][0]
        self.assertEqual([f["note"] for f in after["facts"]], ["喜欢用星绘"])
        self.assertNotIn("冲段位", after["notes"])
        # What she tells the model changes with it.
        self.assertNotIn("冲段位", "".join(self.memory.get_member_profiles(A, sender_id="20001")))
        self.assertFalse(
            self.ask(self.panel.memory, "forget", group=key, member=mine["id"], fact=gone["id"])["ok"]
        )
        # Handles do not outlive the process that issued them.
        self.assertFalse(
            self.ask(Panel(self.plugin).memory, "forget", group=key, member=mine["id"], fact=after["facts"][0]["id"])["ok"]
        )

    def test_memory_edits_check_identity_revision_and_distinguish_hidden_from_confirmed(self):
        self.log("A")
        self.log("B")
        key = self.room("A")
        self.memory.record_message(A, "20001", "小橘", "我喜欢观星")
        self.memory.record_message(A, "20001", "阿橘", "我今晚去观星")
        self.memory.record_message(A, "20002", "白给大师", "今晚我也去观星")
        ids = [r["id"] for r in self.memory.fetch_unsummarized_batch(A)]
        self.memory.commit_digest(A, ids[-1], 3, "晚上的约定", [{
            "source_id": "M1", "sender_id": "U1", "kind": "preference", "source_kind": "self",
            "note": "喜欢观星", "evidence": "我喜欢观星",
        }], message_ids=ids, experiences=[{"source_ids": ["M2", "M3"], "note": "今晚一起去观星"}])

        def member():
            return self.ok(self.panel.memory, "members", group=key, q="小橘")["items"][0]

        me = member()
        self.assertEqual((me["aliases"], me["nickname"]), (["小橘"], "阿橘"))
        fact, = me["facts"]
        self.assertEqual((fact["source"], fact["evidence"], fact["speaker"]), ("self", "我喜欢观星", "小橘"))
        body = dict(member=me["id"], fact=fact["id"], op="hide")
        self.assertFalse(self.ask(self.panel.memory, "fact", group=self.room("B"), **body)["ok"])
        self.assertFalse(self.ask(self.panel.memory, "fact", group=key, user="api_key:dev", **body)["ok"])
        self.ok(self.panel.memory, "fact", group=key, **body)
        self.assertFalse(member()["notes"])
        self.assertFalse(self.ask(self.panel.memory, "fact", group=key, **body)["ok"])
        body.update(fact=member()["facts"][0]["id"], op="confirm", note="喜欢看星星")
        self.ok(self.panel.memory, "fact", group=key, **body)
        self.assertIn("喜欢看星星", member()["notes"])
        self.assertEqual(member()["facts"][0]["source"], "manual")
        for section in ("experiences", "digests"):
            item, = self.ok(self.panel.memory, section, group=key)["items"]
            if section == "experiences":
                self.assertEqual(len(item["evidence"]), 2)
                self.assertNotIn("20001", str(item))
            change = dict(section=section, op="hide", id=item["id"])
            self.assertFalse(self.ask(self.panel.memory, "change", group=self.room("B"), **change)["ok"])
            self.ok(self.panel.memory, "change", group=key, **change)
            self.assertFalse(self.ask(self.panel.memory, "change", group=key, **change)["ok"])
        self.assertFalse(self.memory.recent_experiences(A))
        self.assertFalse(self.memory.get_recent_digests(A))

    def test_held_messages_use_scoped_handles_and_return_to_the_queue(self):
        self.log("A")
        key = self.room("A")
        self.plugin.background = BackgroundGuard(self.cfg)
        self.memory.exclude = self.plugin.background
        self.memory.record_message(A, "20001", "阿橘", "@某人 xyz", authored="xyz")
        with self.memory._connect() as db:
            db.execute("UPDATE group_messages SET summarized=2, hold_reason='输入拦截'")
        self.plugin.background.refresh(self.memory, A)
        self.assertNotIn("xyz", self.memory.build_tiered_group_context(A, "[阿橘/21:15:40]: [At: x] xyz"))
        item, = self.ok(self.panel.memory, "held", group=key)["items"]
        self.assertEqual((item["reason"], item["nickname"]), ("输入拦截", "阿橘"))
        body = dict(section="held", group=key, id=item["id"], op="restore")
        self.cfg["memory_exclude_terms"] = ["xYz"]
        self.assertFalse(self.ask(self.panel.memory, "change", **body)["ok"])
        self.cfg["memory_exclude_terms"] = []
        self.ok(self.panel.memory, "change", **body)
        self.assertFalse(self.ask(self.panel.memory, "change", **body)["ok"])
        self.assertFalse(self.memory.exclude(A, "xyz"))
        self.assertEqual(len(self.memory.fetch_unsummarized_batch(A)), 1)
        pending, = self.ok(self.panel.memory, "backlog", group=key)["items"]
        self.assertNotEqual(pending["id"], item["id"])
        self.ok(self.panel.memory, "change", section="backlog", group=key, id=pending["id"], op="hold")
        self.assertFalse(self.memory.fetch_unsummarized_batch(A))
        self.assertTrue(self.memory.exclude(A, "xyz"))
        self.assertEqual(self.ok(self.panel.memory, "held", group=key)["items"][0]["reason"], "手动隔离")

    def test_digests_and_glossary(self):
        self.log("A")
        for i in range(3):
            self.learn(A, "20001", "阿橘", [f"第 {i} 批"])
        self.learn(
            A,
            "20001",
            "阿橘",
            ["上分车就是一起排位的车队"],
            glossary=[{"term": "上分车", "meaning": "一起排位的车队"}],
        )
        with self.memory._connect() as db:
            db.execute(
                "INSERT INTO group_glossary VALUES(?,?,?,?,?,?)",
                (A, "旧词", "旧词", "过期的说法", 2, time.time() - 5),
            )
            db.execute(
                "INSERT INTO group_glossary VALUES(?,?,?,?,?,?)",
                (A, "新词", "新词", "只听过一次", 1, time.time() + 500),
            )
        key = self.room("A")
        page = self.ok(self.panel.memory, "digests", group=key, size=3)
        self.assertEqual((page["total"], len(page["items"])), (4, 3))
        times = [d["created_at"] for d in page["items"]]
        self.assertEqual(times, sorted(times, reverse=True))
        self.assertEqual(page["items"][0]["msg_count"], 1)
        rest = self.ok(self.panel.memory, "digests", group=key, size=3, page=2)
        self.assertEqual(len(rest["items"]), 1)

        words = self.ok(self.panel.memory, "glossary", group=key)
        self.assertEqual(
            [(w["term"], w["meaning"], w["used"]) for w in words["items"]],
            [("上分车", "一起排位的车队", True), ("新词", "只听过一次", False)],
        )
        self.assertFalse(self.ask(self.panel.memory, "nothing", group=key)["ok"])

        self.cfg["enable_group_memory"] = False
        self.plugin.journal = NS(store=ReviewStore(self.dir, self.cfg, None))
        self.assertFalse(self.ask(self.panel.memory, "digests", group=key)["ok"])

    def test_lore_library_reads_what_retrieval_reads(self):
        lore = self.panel.lore
        with closing(sqlite3.connect(LORE.as_uri() + "?mode=ro", uri=True)) as db:
            entries = db.execute(
                "SELECT COUNT(*) FROM (SELECT 1 FROM lore_chunks GROUP BY title, category)"
            ).fetchone()[0]
            aliases = db.execute("SELECT COUNT(*) FROM entity_aliases").fetchone()[0]
            first = db.execute(
                "SELECT id, content FROM lore_chunks WHERE title='星绘' AND category='超弦体' ORDER BY id"
            ).fetchall()
        view = self.ok(lore, "overview")
        self.assertEqual((view["stats"]["titles"], view["stats"]["aliases"]), (entries, aliases))
        self.assertEqual(sum(c["titles"] for c in view["categories"]), entries)
        chunks = [c["chunks"] for c in view["categories"]]
        self.assertEqual(chunks, sorted(chunks, reverse=True))

        page = self.ok(lore, "entries", category="超弦体", size=5)
        self.assertEqual(len(page["items"]), 5)
        self.assertTrue(all(e["category"] == "超弦体" for e in page["items"]))
        everything = self.ok(lore, "entries", size=1)
        self.assertEqual(everything["total"], entries)
        # 「守护星芒」 is a name for her skill, not a page title.
        named = self.ok(lore, "entries", q="守护星芒")
        self.assertIn("星绘", [e["title"] for e in named["items"]])
        self.assertEqual(self.ok(lore, "entries", q="没有这种东西")["total"], 0)

        entry = self.ok(lore, "entry", title="星绘", category="超弦体")
        self.assertEqual([c["id"] for c in entry["chunks"]], [r[0] for r in first])
        self.assertEqual(entry["total"], len(first))
        self.assertFalse(entry["chunks"][0]["text"].startswith("【"))
        self.assertIn(entry["chunks"][0]["text"], first[0][1])
        self.assertIn("守护星芒", [a["alias"] for a in entry["aliases"]])
        kin = {r["title"]: r["kin"] for r in entry["related"]}
        self.assertEqual(kin["星绘/誓约"], "同名页面")
        self.assertIn("羁绊剧情", kin.values())
        self.assertNotIn("星绘", kin)
        self.assertLessEqual(len(kin), 14)
        back = self.ok(lore, "entry", title="星绘/誓约", category="")
        self.assertEqual(back["category"], "誓约")
        self.assertEqual({r["title"]: r["kin"] for r in back["related"]}["星绘"], "主条目")
        # The same title lives in two categories. Each opens its own page.
        for category in ("超弦体", "星绘诊疗笔记(主观记忆)"):
            self.assertEqual(
                self.ok(lore, "entry", title="奥黛丽·格罗夫", category=category)["category"], category
            )
        self.assertFalse(self.ask(lore, "entry", title="不存在的条目")["ok"])

        table = self.ok(lore, "aliases", size=100)
        self.assertEqual(table["total"], aliases)
        self.assertEqual(len(table["items"]), min(aliases, 100))
        self.assertTrue(
            all("大狙" in a["alias"] + a["target"] for a in self.ok(lore, "aliases", q="大狙")["items"])
        )

        text = "小绘，守护星芒冷却要多久"
        library = self.plugin.lore_db
        titles, _ = library.detect_entities(text, "")
        expected = library.entity_hits(titles, f"{text} ", 4, max_chars=2000)
        probe = self.ok(lore, "probe", q=text)
        self.assertEqual([h["id"] for h in probe["hits"]], [i for i, _ in expected])
        self.assertEqual([n["target"] for n in probe["names"]], titles)
        self.assertIn("守护星芒", [n["alias"] for n in probe["names"]])
        self.assertFalse({h["id"] for h in probe["hits"]} & {h["id"] for h in probe["search"]})
        self.assertEqual(probe["limit"], {"top": 4, "chars": 2000})
        self.cfg.update(enable_lore_pre_inject=False)
        self.assertEqual(self.ok(lore, "probe", q=text)["hits"], [])
        quiet = self.ok(lore, "probe", q="今天晚上吃什么")
        self.assertEqual((quiet["names"], quiet["hits"]), ([], []))
        for bad in ({"q": ""}, {"q": "长" * 501}, {"q": 3}):
            self.assertFalse(self.ask(lore, "probe", **bad)["ok"])
        self.assertFalse(self.ask(lore, "write")["ok"])
        # The library is open to any signed-in account. It holds no chat.
        self.assertTrue(self.ask(lore, "overview", user="bob")["ok"])

    def test_look_is_kept_per_account(self):
        save = self.panel._save_look
        self.assertEqual(self.boot()["look"], "")
        self.assertEqual(asyncio.run(self.panel.panel("alice", {"action": "look", "look": "lobby"})), {"ok": True, "look": "lobby"})
        save("bob", "tablet")
        self.assertEqual(self.boot()["look"], "lobby")
        self.assertEqual(self.boot("bob")["look"], "tablet")
        self.assertEqual(Panel(self.plugin)._looks(), {"alice": "lobby", "bob": "tablet"})
        for user, look in (("alice", "neon"), ("api_key:alice", "paper"), ("", "paper"), (None, "paper")):
            self.assertFalse(
                asyncio.run(self.panel.panel(user, {"action": "look", "look": look}))["ok"]
            )
        for i in range(70):
            save(f"user{i}", "paper")
        self.assertEqual(len(self.panel._looks()), 64)
        self.panel.prefs.write_text("not json", encoding="utf8")
        self.assertEqual(self.boot()["look"], "")
        self.assertFalse(asyncio.run(self.panel.panel("alice", {"action": "other"}))["ok"])

    def test_lights_are_kept_per_account_next_to_the_look(self):
        def panel(user, **body):
            return asyncio.run(self.panel.panel(user, body))

        self.assertEqual(self.boot()["shade"], "")
        self.assertEqual(panel("alice", action="shade", shade="dark"), {"ok": True, "shade": "dark"})
        self.assertTrue(panel("alice", action="look", look="tablet")["ok"])
        self.assertTrue(panel("bob", action="shade", shade="light")["ok"])
        mine = self.boot()
        self.assertEqual((mine["look"], mine["shade"]), ("tablet", "dark"))
        self.assertEqual(self.boot("bob")["shade"], "light")
        # Empty hands the choice back to the dashboard, and nothing is kept for the account.
        self.assertEqual(panel("alice", action="shade", shade=""), {"ok": True, "shade": ""})
        mine = self.boot()
        self.assertEqual((mine["look"], mine["shade"]), ("tablet", ""))
        kept = json.loads(self.panel.prefs.read_text(encoding="utf8"))
        self.assertEqual((kept["looks"], kept["shades"]), ({"alice": "tablet"}, {"bob": "light"}))
        for user, shade in (("alice", "dim"), ("alice", None), ("api_key:alice", "dark"), ("", "dark")):
            self.assertFalse(panel(user, action="shade", shade=shade)["ok"])
        # What the file should not hold is not passed on to the page.
        self.panel.prefs.write_text(
            json.dumps({"shades": {"alice": ["dark"]}, "looks": "paper"}), encoding="utf8"
        )
        mine = self.boot()
        self.assertEqual((mine["look"], mine["shade"]), ("", ""))

    def test_a_file_held_for_a_moment_does_not_lose_the_choice(self):
        # Windows refuses to swap a file that another program has open, even briefly.
        real, refused = Path.replace, []

        def held_twice(staged, target):
            if len(refused) < 2:
                refused.append(target)
                raise PermissionError(13, "held by another program")
            return real(staged, target)

        with patch.object(Path, "replace", held_twice), patch("xiaohui.panel.time.sleep") as nap:
            answer = asyncio.run(self.panel.panel("alice", {"action": "shade", "shade": "dark"}))
        self.assertEqual(answer, {"ok": True, "shade": "dark"})
        self.assertEqual((refused, nap.call_count), ([self.panel.prefs] * 2, 2))
        self.assertEqual(self.boot()["shade"], "dark")
        # Held for good: the page is told, and what was kept before stays as it was.
        held = PermissionError(13, "still held")
        with patch.object(Path, "replace", side_effect=held), patch("xiaohui.panel.time.sleep"):
            answer = asyncio.run(self.panel.panel("alice", {"action": "shade", "shade": "light"}))
        self.assertEqual(answer, {"ok": False, "error": "开关灯没有存下来，这次先这样用"})
        self.assertEqual(self.boot()["shade"], "dark")

    def test_names_of_a_room_so_the_page_can_cover_them_inside_a_sentence(self):
        now = time.time()
        self.log("A", "早", nickname="阿橘", at=now - 40)
        self.log("A", "阿橘来了", nickname="咸鱼翻身", at=now - 30)
        self.log("A", "又是我", nickname="阿橘", at=now - 20)
        self.log("B", "别的群", nickname="路人", at=now - 10)
        self.learn(A, "u9", "不吃香菜", ["晚上好"])
        self.learn(B, "u7", "隔壁的", ["在吗"])
        key = self.room("A")
        # Whoever spoke last comes first, each name once, and only this room's names:
        # first the ones in its records, then the ones group memory knows.
        names = self.ok(self.panel.names, "names", group=key)["names"]
        self.assertEqual(names, ["阿橘", "咸鱼翻身", "不吃香菜"])
        routed = asyncio.run(self.panel.panel("alice", {"action": "names", "group": key}))
        self.assertEqual(routed["names"], names)
        # Names come out of the chat, so they sit behind the same door as the records.
        self.assertFalse(self.ask(self.panel.names, "names", user="bob", group=key)["ok"])
        for bad in ("f" * 24, "x", None):
            self.assertFalse(self.ask(self.panel.names, "names", group=bad)["ok"])
        # Without group memory there are still the names in the records.
        self.plugin.journal = NS(store=ReviewStore(self.dir, self.cfg, None))
        self.assertEqual(
            self.ok(self.panel.names, "names", group=key)["names"], ["阿橘", "咸鱼翻身"]
        )
        self.cfg["review_groups"] = ["B"]
        self.plugin.journal = NS(store=ReviewStore(self.dir, self.cfg, self.memory))
        self.assertFalse(self.ask(self.panel.names, "names", group=key)["ok"])

    def test_unsaved_reviews_wait_per_account_and_go_with_their_record(self):
        self.cfg["reviewers"] = ["alice", "carol"]
        self.plugin.journal = NS(store=ReviewStore(self.dir, self.cfg, self.memory))
        first, second = self.log("A", "第一句"), self.log("A", "第二句")
        other = self.log("B", "别的群")
        key, far = self.room("A"), self.room("B")
        draft = {"ds": 4, "rs": 0, "preferred": "  晚点再来  ", "note": "", "approved": True, "revision": 0}

        def keep(record, value, user="alice", group=key):
            return self.ask(self.panel.draft, "draft", user=user, group=group, id=record, draft=value)

        def kept(user="alice", group=key):
            return self.ok(self.panel.drafts, "drafts", user=user, group=group)["items"]

        self.assertEqual(kept(), {})
        before = time.time()
        self.assertEqual(keep(first["id"], draft), {"ok": True, "kept": True})
        mine = kept()
        self.assertEqual(list(mine), [str(first["id"])])
        saved = mine[str(first["id"])]
        self.assertGreaterEqual(saved.pop("at"), before)
        self.assertEqual(saved, {**draft, "preferred": "晚点再来"})
        # One account's drafts are its own, and a room lists only its own records.
        self.assertTrue(keep(second["id"], {**draft, "ds": 1}, user="carol")["ok"])
        self.assertTrue(keep(other["id"], draft, group=far)["ok"])
        self.assertEqual(list(kept()), [str(first["id"])])
        self.assertEqual(list(kept(user="carol")), [str(second["id"])])
        self.assertEqual(list(kept(group=far)), [str(other["id"])])
        # Typing on replaces the draft; null drops it.
        self.assertTrue(keep(first["id"], {**draft, "note": "再想想"})["ok"])
        self.assertEqual(kept()[str(first["id"])]["note"], "再想想")
        self.assertEqual(keep(first["id"], None), {"ok": True, "kept": False})
        self.assertEqual(kept(), {})
        routed = asyncio.run(self.panel.panel("alice", {"action": "drafts", "group": far}))
        self.assertEqual(list(routed["items"]), [str(other["id"])])
        # Only for a record of this room, in the shape of the form, behind the review door.
        self.assertFalse(keep(other["id"], draft)["ok"])
        self.assertFalse(keep(10**6, draft)["ok"])
        for bad in (
            {**draft, "ds": 6},
            {**draft, "rs": "3"},
            {**draft, "preferred": "长" * 2401},
            {**draft, "note": 5},
            {**draft, "revision": -1},
            "晚点再来",
        ):
            self.assertFalse(keep(first["id"], bad)["ok"], bad)
        for bad in ({}, {"id": 0}, {"id": "1"}):
            self.assertFalse(self.ask(self.panel.draft, "draft", group=key, draft=draft, **bad)["ok"])
        self.assertFalse(keep(first["id"], draft, user="bob")["ok"])
        self.assertFalse(self.ask(self.panel.drafts, "drafts", user="bob", group=key)["ok"])
        self.assertFalse(self.ask(self.panel.drafts, "drafts", group="f" * 24)["ok"])
        # A draft goes when its record does: deleted by hand, or past its keeping time.
        self.assertTrue(keep(first["id"], draft)["ok"])
        self.assertTrue(keep(second["id"], draft)["ok"])
        self.store.handle(
            "alice", {"action": "delete", "group": key, "id": first["id"], "revision": 0}
        )
        self.assertEqual(list(kept()), [str(second["id"])])
        with self.store._db() as db:
            db.execute(
                "UPDATE activities SET at=? WHERE id=?", (time.time() - 86400 * 15, second["id"])
            )
        self.assertEqual(kept(), {})
        on_file = json.loads(self.panel.prefs.read_text(encoding="utf8"))["drafts"]
        self.assertEqual(list(on_file["alice"]), [f"{far}/{other['id']}"])
        # The oldest give way past the limit, and a draft left for longer than records live is dropped.
        many = [self.log("A", f"第 {i} 句") for i in range(23)]
        for row in many:
            self.assertTrue(keep(row["id"], draft)["ok"])
        self.assertEqual(list(kept()), [str(row["id"]) for row in many[-20:]])
        stale = json.loads(self.panel.prefs.read_text(encoding="utf8"))
        stale["drafts"]["alice"][f"{key}/{many[-1]['id']}"]["at"] = time.time() - 86400 * 15
        self.panel.prefs.write_text(json.dumps(stale), encoding="utf8")
        self.assertTrue(keep(many[-2]["id"], draft)["ok"])
        self.assertNotIn(str(many[-1]["id"]), kept())
        # With review switched off there is nothing to ask.
        self.plugin.journal = NS(store=ReviewStore(self.dir / "off", {}, None))
        self.assertFalse(self.ask(self.panel.drafts, "drafts", group=key)["ok"])
        self.assertFalse(keep(many[-2]["id"], draft)["ok"])

    def test_extension_menu_and_requests_check_permission_separately(self):
        entry = {"id": "extra", "title": "测试页", "subtitle": "Extra"}
        extension = NS(permitted=lambda username: username == "alice", panel=AsyncMock(return_value={"ok": True}))
        self.plugin.extensions = {"extra": (entry, extension)}
        self.assertEqual(asyncio.run(self.panel.boot("alice"))["pages"], [entry])
        self.assertEqual(asyncio.run(self.panel.boot("bob"))["pages"], [])
        body = {"action": "extension", "page": "extra"}
        self.assertTrue(asyncio.run(self.panel.panel("alice", body))["ok"])
        for name in ("bob", "api_key:test"):
            self.assertFalse(asyncio.run(self.panel.panel(name, body))["ok"])
        self.assertFalse(asyncio.run(self.panel.panel("alice", {**body, "page": "missing"}))["ok"])
        extension.panel.assert_awaited_once_with("alice", body)

    def test_filtered_pages_use_the_entire_room_and_keep_permissions(self):
        self.log("B", model="elsewhere")
        for i in range(5):
            self.log("A", text=f"上分 {i}", stage="已撤销", model="local", mode="casual")
        self.log("A", text="上分", stage="已撤销", model="local", mode="assistant")
        self.log("A", text="上分", stage="已撤销", model="second", mode="casual")
        key = self.room("A")
        self.assertEqual(self.ok(self.panel.counts, "counts", group=key)["models"], ["local", "second"])
        filters = dict(group=key, model="local", mode="casual", q="上分", status="pending", page=2, size=3)
        all_rows = self.store.handle("alice", dict(action="list", **filters))
        near = self.ok(self.panel.records, "records", kind="near", **filters)
        self.assertEqual(near, all_rows)
        self.assertEqual((near["total"], len(near["items"])), (5, 2))
        for size in (15, 30, 50, 100):
            request = dict(action="list", group=key, size=size)
            self.assertEqual(self.store.handle("alice", request)["total"], 7)
            self.assertFalse(self.store.handle("bob", request)["ok"])
        for invalid in ({"size": 101}, {"mode": []}, {"model": 4}):
            self.assertFalse(self.store.handle("alice", dict(action="list", group=key, **invalid))["ok"])

    def test_page_asks_only_for_what_the_backend_and_the_sample_data_answer(self):
        page = ROOT / "design" / "pages" / "pages.js"
        if not page.is_file():
            self.skipTest("design sources are not part of this checkout")
        script = page.read_text(encoding="utf-8")
        asked = set(re.findall(r'call\("panel",\s*\{\s*action:\s*"(\w+)"', script))
        asked |= set(re.findall(r'\{ action: split \? "(\w+)"', script))
        expected = {"boot", "counts", "records", "summary", "names", "look", "shade", "drafts", "draft", "summarize"}
        self.assertEqual(asked, expected)
        sample = (ROOT / "design" / "pages" / "demo-data.js").read_text(encoding="utf-8")
        answered = sample[sample.index("function panel(body)") : sample.index("function review(body)")]
        for action in sorted(asked):
            with self.subTest(action=action):
                data = asyncio.run(self.panel.panel("alice", {"action": action}))
                self.assertNotEqual(data.get("error"), "操作无效")
                # The static pages and the site's trial page have no backend: the sample data stands in.
                self.assertIn(f'a === "{action}"', answered)
        self.assertEqual(asyncio.run(self.panel.panel("alice", {"action": "nope"}))["error"], "操作无效")

    def test_routes_and_request_handling(self):
        routes = []
        self.panel.register(NS(register_web_api=lambda *a: routes.append(a)))
        self.assertEqual(
            [(r[0], r[2]) for r in routes],
            [(f"/{PLUGIN}/{name}", ["POST"]) for name in ("panel", "lore", "memory")],
        )
        # Without review, group memory has no route at all.
        off = []
        quiet = NS(**{**vars(self.plugin), "journal": NS(store=ReviewStore(self.dir / "off", {}, None))})
        Panel(quiet).register(NS(register_web_api=lambda *a: off.append(a[0])))
        self.assertEqual(off, [f"/{PLUGIN}/panel", f"/{PLUGIN}/lore"])
        web = types.ModuleType("astrbot.api.web")
        web.json_response = lambda body, **kw: (body, kw)
        modules = {
            "astrbot": types.ModuleType("astrbot"),
            "astrbot.api": types.ModuleType("astrbot.api"),
            "astrbot.api.web": web,
        }

        def call(handler, payload, size=2):
            web.request = NS(
                username="bob",
                body=AsyncMock(return_value=b"x" * size),
                json=AsyncMock(return_value=payload),
            )
            with patch.dict(sys.modules, modules):
                return asyncio.run(handler())

        body, extra = call(routes[1][1], {"action": "overview"})
        self.assertTrue(body["ok"])
        self.assertEqual(extra["headers"], {"Cache-Control": "no-store"})
        self.assertFalse(call(routes[1][1], {"action": "overview"}, size=40000)[0]["ok"])
        for payload in (None, [], {"action": 3}, {}):
            for route in routes:
                self.assertFalse(call(route[1], payload)[0]["ok"])
        self.assertTrue(call(routes[0][1], {"action": "boot"})[0]["ok"])
        self.assertFalse(call(routes[2][1], {"action": "members", "group": "0" * 24})[0]["ok"])


class ViewTests(unittest.TestCase):
    """views/starboard/index.html is generated from design/ and ships with the plugin."""

    def test_shipped_view_is_current_and_only_talks_to_the_backend(self):
        source = ROOT / "design" / "system" / "bundle.py"
        if not source.is_file():
            self.skipTest("design sources are not part of this checkout")
        spec = importlib.util.spec_from_file_location("starboard_bundle", source)
        bundle = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bundle)
        self.assertEqual(bundle.stale(), [], "run: python design/system/bundle.py")
        view = (ROOT / "views" / "starboard" / "index.html").read_text(encoding="utf-8")
        # The shipped page carries the adapter for the AstrBot bridge, never the made-up sample chat.
        self.assertIn("window.StarboardAPI =", view)
        self.assertNotIn("window.StarboardDemo =", view)
        # AstrBot puts its bridge script before the first closing body tag it finds.
        self.assertEqual(view.lower().count("</body"), 1)
        self.assertTrue(view.rstrip().endswith("</body>\n</html>"))
        # One self-contained file: nothing is loaded from elsewhere, nothing calls out.
        self.assertEqual(re.findall(r'<(?:link|script|img|iframe)\b[^>]*\b(?:href|src)=', view), [])
        self.assertEqual(re.findall(r"https?://(?!www\.w3\.org/)[^\s\"')]*", view), [])


if __name__ == "__main__":
    unittest.main()
