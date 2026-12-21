import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from xiaohui.memory import GroupMemoryStore
from xiaohui.review import ReviewStore, scrub


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.memory = GroupMemoryStore(self.dir / "memory.db")
        self.cfg = {
            "enable_review": True,
            "review_groups": ["A", "demo:GroupMessage:B"],
            "reviewers": ["alice"],
            "review_max_events": 100,
            "review_retention_days": 2,
        }
        self.db = ReviewStore(self.dir, self.cfg, self.memory)

    def log(self, group, text="看到了吗", **kw):
        row = {
            "at": time.time(),
            "text": text,
            "stage": "旁听",
            "nickname": "小智",
            "reason": "没有足够信息",
            "kind": "silent",
            **kw,
        }
        self.db.capture("demo:GroupMessage:" + group, group, group, row)
        return row

    def api(self, action, **body):
        response = self.db.handle("alice", dict(action=action, **body))
        self.assertTrue(response["ok"], response)
        return response

    def room(self):
        return self.api("groups")["groups"][0]["id"]

    def test_disabled_and_permission(self):
        for c in ({}, {"enable_review": True, "review_groups": []}):
            other = ReviewStore(self.dir / "never-created", c, self.memory)
            self.assertFalse(other.enabled)
            self.assertFalse(other.path.exists())
        self.log("Z")
        self.assertEqual(self.api("groups")["groups"], [])
        self.log("A")
        for user in (None, "", "api_key:alice", "bob"):
            self.assertFalse(self.db.handle(user, {"action": "groups"})["ok"])
        self.assertFalse(
            self.db.handle(
                "alice", {"action": "list", "group": self.room(), "size": 500}
            )["ok"]
        )
        self.assertNotIn("GroupMessage", str(self.api("groups")))
        other = ReviewStore(self.dir, {**self.cfg, "review_groups": ["B"]}, self.memory)
        self.assertFalse(
            other.handle("alice", {"action": "list", "group": self.room()})["ok"]
        )

    def test_room_boundaries_and_profiles(self):
        self.log("B", "其他群的内容")
        other = self.room()
        row = self.log("A", "第一条")
        key = self.room()
        self.log("A", "第二条")
        self.assertNotEqual(key, other)
        self.assertFalse(
            self.db.handle(
                "alice", {"action": "detail", "group": other, "id": row["id"]}
            )["ok"]
        )
        self.assertEqual(self.api("list", group=key, q="二条")["total"], 1)
        one = self.api("list", group=key, size=1, page=2)["items"][0]
        self.assertEqual(one["text"], "第一条")
        ctx = self.api("detail", group=key, id=one["id"])["item"]["context"]
        self.assertEqual(
            [(r["text"], r["focus"]) for r in ctx],
            [("第一条", True), ("第二条", False)],
        )
        for gid, nick in [("A", "小智"), ("B", "小满")]:
            self.memory.record_message(
                "demo:GroupMessage:" + gid, "777111222", nick, "hello"
            )
        people = self.api("profiles", group=key)
        self.assertNotIn("777111222", str(people))
        self.assertEqual([i["nickname"] for i in people["items"]], ["小智"])

    def test_only_human_approved_examples_export_without_future_information(self):
        a = self.log(
            "A",
            "小智的提问 @成员甲 哦",
            draft="丢弃的回答",
            quote="上轮问题",
            caption="球衣 12 号",
            model="model-x",
            decision={"私有数据": "不导出"},
        )
        key = self.room()
        b = self.log("A", "后续回答")
        self.log("A", "未来的隐私消息")
        first = {"group": key, "id": a["id"], "revision": 0}
        for fields in (
            {"approved": True},
            {"approved": "false"},
            {"decision_score": True},
            {"reply_score": 6},
            {"note": "x" * 801},
        ):
            self.assertFalse(
                self.db.handle("alice", dict(action="save", **first, **fields))["ok"]
            )
        item = self.api(
            "save",
            **first,
            decision_score=2,
            reply_score=1,
            preferred="真的看得见啦",
            note="私有备注",
        )["item"]
        self.assertEqual(self.api("export", group=key)["jsonl"], "")
        self.assertFalse(self.db.handle("alice", dict(action="save", **first))["ok"])
        first["revision"] = item["revision"]
        self.api(
            "save", **first, preferred="真的看得见啦", approved=True, note="私有备注"
        )
        self.api(
            "save", group=key, id=b["id"], revision=0, preferred="SKIP", approved=True
        )
        self.assertEqual(self.api("list", group=key, status="pending")["total"], 1)
        self.assertEqual(self.api("list", group=key, status="approved")["total"], 2)
        result = self.api("export", group=key)
        for word in [
            "model-x",
            "私有数据",
            "丢弃的回答",
            "未来的隐私消息",
            "成员甲",
            "小智",
            "私有备注",
            "SKIP",
        ]:
            self.assertNotIn(word, result["jsonl"])
        reply, skip = map(json.loads, result["jsonl"].splitlines())
        self.assertEqual(
            reply["messages"][-1], {"role": "assistant", "content": "真的看得见啦"}
        )
        self.assertIn("球衣 12 号", reply["messages"][0]["content"])
        self.assertNotIn("后续回答", str(reply))
        self.assertEqual(skip["action"], "pass")
        self.assertEqual(len(skip["messages"]), 1)

    def test_arrival_order_and_model_breakdown(self):
        now = time.time()
        row = self.log("A", "后发的文字", at=now, model="test")
        key = self.room()
        self.log("A", "先到的慢图", at=now - 10, model="test")
        self.assertEqual(self.api("list", group=key)["items"][0]["text"], "后发的文字")
        self.assertEqual(
            self.api("detail", group=key, id=row["id"])["item"]["context"][0]["text"],
            "先到的慢图",
        )
        self.api("save", group=key, id=row["id"], revision=0, decision_score=3)
        stat = self.api("summary", group=key)["items"][0]
        self.assertEqual(
            (stat["dn"], stat["decision"], stat["rn"], stat["response"]),
            (1, 3, 0, None),
        )
        self.assertNotIn("后发的文字", str(stat))

    def test_deleted_cannot_reappear_and_races_do_not_overwrite(self):
        row = self.log("A")
        key = self.room()
        req = {
            "action": "save",
            "group": key,
            "id": row["id"],
            "revision": 0,
            "preferred": "答案",
            "approved": True,
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            res = list(pool.map(lambda _: self.db.handle("alice", req), [1, 2]))
        self.assertEqual(sum(r["ok"] for r in res), 1)
        row["reply"] = "迟到的发言"
        self.db.capture("demo:GroupMessage:A", "A", "A", row)
        self.assertEqual(self.api("export", group=key)["count"], 0)
        self.api("delete", group=key, id=row["id"], revision=2)
        self.db.capture("demo:GroupMessage:A", "A", "A", row)
        self.assertEqual(self.api("list", group=key)["items"], [])

    def test_retention_and_data_minimization(self):
        self.assertEqual(scrub("密码：不要记录"), "[隐去]")
        self.assertNotIn("示范凭据", scrub('群友的api_key="示范凭据"'))
        self.assertNotIn("abc.com", scrub("https://abc.com/private"))
        self.assertNotIn("7654321", scrub("QQ 7654321"))
        self.log("A", at=time.time() - 3 * 86400)
        self.assertFalse(self.api("groups")["groups"])
        with patch(
            "xiaohui.review.secrets.token_hex",
            return_value="a" * 8 + "1234567890123456",
        ):
            for i in range(103):
                self.log("B", str(i))
        self.assertEqual(self.api("list", group=self.room())["total"], 100)
        self.assertEqual(len(self.api("list", group=self.room())["items"]), 20)
        self.assertNotIn("memory.db", str(self.api("groups")))
