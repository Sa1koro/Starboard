"""朝露公馆（RP 特别版）的测试：接戏、禁书库的权限，和 extensions/library/ 里的文档。"""

import ast
import asyncio
import copy
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch

import test_plugin_replay as replay

from tools.package_plugin import PLUGIN_ID
from xiaohui.observatory import VERSION
from xiaohui.settings import settings

ROOT = Path(__file__).resolve().parents[1]
MANOR = ROOT / "extensions" / "library"


class Event(replay.Event):
    """The replayed event, with the calls the manor uses to answer it and to stop it."""

    stopped = False

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.sent = []

    def is_admin(self):
        return False

    def is_stopped(self):
        return self.stopped

    def stop_event(self):
        self.stopped = True

    async def send(self, result):
        self.sent.append(result)


class InstalledManor(unittest.IsolatedAsyncioTestCase):
    """The installed RP package, set up as in test_plugin_replay.py, without the tests there."""

    setUpClass = classmethod(replay.InstalledPlugin.setUpClass.__func__)
    setUp = replay.InstalledPlugin.setUp
    receive = replay.InstalledPlugin.receive
    direct = replay.InstalledPlugin.direct

    def ev(self, *a, **kw):
        return Event(self.comp, *a, **kw)

    async def test_library_reads_only_selected_uploads_alongside_local_books(self):
        folder = self.app.data_dir / "files" / "tavern" / "tavern_files"
        folder.mkdir(parents=True)
        local = self.app.data_dir / "卡丘小说"
        local.mkdir()
        for path, title in (
            (folder / "a.txt", "已选小说"), (folder / "b.txt", "已移除的小说"),
            (folder.parent / "other.txt", "其他目录"), (local / "c.txt", "本地小说"),
        ):
            path.write_text(title + "，星绘合上了书，站在星庇所门口看着天边升起的月亮，转身朝我挥了挥手。", encoding="utf8")
        self.app.cfg["tavern_files"] = [
            "files/tavern/tavern_files/a.txt", "files/tavern/tavern_files/../other.txt",
        ]
        index = await self.app.tavern.library()
        self.assertEqual(index.books, 2)
        self.assertEqual({p.split("，")[0] for p in index.passages}, {"已选小说", "本地小说"})

    async def test_library_page_access_and_local_preview(self):
        books = self.app.data_dir / "卡丘小说"
        books.mkdir()
        (books / "demo.txt").write_text(
            "“前辈，烟花大会还有一会儿呢。”星绘抖开一张蓝格子野餐布，小心地把四角压在石头底下。",
            encoding="utf8",
        )
        panel = self.app.panel
        body = {"action": "extension", "page": "library", "query": "烟花大会"}
        self.assertEqual((await panel.boot("owner"))["pages"], [])
        self.assertFalse((await panel.panel("owner", body))["ok"])
        self.app.cfg["tavern_readers"] = ["owner", "api_key:example"]
        self.assertEqual((await panel.boot("owner"))["pages"][0]["title"], "禁书库")
        for user in ("other", "api_key:example"):
            self.assertEqual((await panel.boot(user))["pages"], [])
            self.assertFalse((await panel.panel(user, body))["ok"])
        data = await panel.panel("owner", body)
        self.assertEqual((data["books"], data["passages"], data["dialogue"]), (1, 1, 1))
        self.assertIn("蓝格子", data["sample"])
        self.assertNotIn("蓝格子", str(await panel.boot("owner")))
        self.assertFalse((await panel.panel("owner", {**body, "query": "a" * 161}))["ok"])
        self.ctx.llm_generate.assert_not_called()

    async def test_tavern_guide_is_a_private_page_with_a_standalone_copy(self):
        panel = self.app.panel
        body = {"action": "extension", "page": "library", "guide": True}
        self.app.cfg["tavern_readers"] = ["owner", "api_key:example"]
        self.assertEqual([p["id"] for p in (await panel.boot("owner"))["pages"]], ["library"])
        for user in ("other", "api_key:example"):
            self.assertFalse((await panel.panel(user, body))["ok"])
        with patch.object(self.app.tavern, "library") as books:
            result = await panel.panel("owner", body)
            books.assert_not_called()
        self.assertEqual(set(result), {"ok", "guide"})
        html = result["guide"]
        self.assertIn('data-look="paper"', html)
        for command in ("/公馆 共演", "/公馆 加入", "/公馆 开始", "/rp ", "/公馆 退出"):
            self.assertIn(command, html)
        self.assertNotRegex(html, r'<(?:link|script|img|iframe)\b[^>]*\b(?:href|src)=')
        self.app.cfg["tavern_readers"] = []
        self.assertFalse((await panel.panel("owner", body))["ok"])

    async def test_tavern_separates_both_sides_from_group_memory_and_review(self):
        await self.app.terminate()
        self.cfg.update(
            enable_review=True, review_groups=["room"], reviewers=["owner"],
            tavern_provider_id="local/qwen",
        )
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        books = self.app.data_dir / "卡丘小说"
        books.mkdir()
        (books / "demo.txt").write_text(
            "“前辈，烟花大会还有一会儿呢。”星绘抖开一张蓝格子野餐布，小心地把四角压在石头底下。",
            encoding="utf-8",
        )
        status = self.ev("公馆 状态", mid="status", direct=True)
        await self.app.cmd_tavern(status)
        self.assertIn("1 篇，1 个片段", status.sent[0])
        self.ctx.llm_generate.assert_not_called()

        line = "（星绘放低声音）“只剩最后一支仙女棒了。”"
        self.ctx.llm_generate.return_value = NS(completion_text="<think>hidden</think>" + line)
        first = self.ev("公馆 开始 烟花大会 散场以后", mid="open", direct=True)
        await self.app.cmd_tavern(first)
        self.assertTrue(first.block and first.is_stopped())
        self.assertEqual(first.sent, ["【朝露公馆】\n" + line])
        args = self.ctx.llm_generate.await_args.kwargs
        self.assertEqual(args["chat_provider_id"], "local/qwen")
        self.assertFalse(args["persist"])
        self.assertEqual(args["contexts"], [])
        self.assertIn("蓝格子野餐布", args["prompt"])
        self.assertTrue(args["prompt"].endswith("烟花大会 散场以后"))
        quote = self.comp.Reply(id="bot-msg", sender_id="bot", message_str=first.sent[0])
        continuation = self.ev("我把它递给你。", quote, mid="second", direct=True)
        await self.receive(continuation)
        self.assertTrue(continuation.is_stopped())
        self.assertEqual(self.ctx.llm_generate.await_count, 2)
        self.assertEqual(self.ctx.llm_generate.await_args.kwargs["contexts"], [
            {"role": "user", "content": "烟花大会 散场以后"},
            {"role": "assistant", "content": line},
        ])
        for e in (first, continuation):
            await self.app.observe_group_message(e)
            e.result = NS(chain=[self.comp.Plain(text=line)], is_llm_result=lambda: True)
            await self.app.remember_speech(e)
            self.assertIsNone(e.get_extra("_xh_decision"))
        u = first.unified_msg_origin
        self.assertFalse(any(self.app.memory.stats(u).values()))
        self.assertFalse(self.app.social.rooms)
        self.assertFalse(self.app.social.windows)
        self.assertFalse(self.app._bg_tasks)
        self.ctx.conversation_manager.get_curr_conversation_id.assert_not_awaited()
        self.ctx.get_current_chat_provider_id.assert_not_awaited()
        self.assertFalse(self.app.journal.store.handle("owner", {"action": "groups"})["groups"])

        # The player can still talk normally in the group between two scene turns.
        ordinary = self.ev("今天去爬山吗", mid="real", direct=True)
        req = await self.direct(ordinary, "好呀。")
        self.assertEqual(self.app.memory.stats(u)["messages"], 1)
        self.assertNotIn("仙女棒", str(req))
        self.assertNotIn("蓝格子野餐布", str(req))
        other = self.ev("rp 去海边", mid="other", direct=True, sender="two")
        await self.app.cmd_tavern(other)
        self.assertFalse(self.ctx.llm_generate.await_args.kwargs["contexts"])
        self.assertNotIn("散场以后", self.ctx.llm_generate.await_args.kwargs["prompt"])
        await self.app.cmd_tavern(self.ev("公馆 退出", mid="end", direct=True))
        self.assertEqual(list(self.app.tavern.scenes), [(u, "two")])
        for quoted in (quote, self.comp.Reply(id="second", sender_id="one")):
            stale = self.ev("引用已结束的戏", quoted, mid="stale", direct=True)
            await self.receive(stale)
            self.assertTrue(stale.is_stopped())
        self.assertEqual(self.app.memory.stats(u)["messages"], 1)
        self.assertEqual(self.ctx.llm_generate.await_count, 3)

    async def test_ensemble_follows_players_across_sender_umos_and_resumes_solo(self):
        self.app.cfg["tavern_provider_id"] = "local"
        old = self.ev("rp 开始 私人雪山", sender="b", mid="solo", direct=True)
        old.unified_msg_origin += ":b"
        await self.app.cmd_tavern(old)
        host = self.ev("公馆 共演 星庇所屋顶，我端来热茶", sender="a", mid="tea", direct=True)
        host.unified_msg_origin += ":a"
        host.get_sender_name = lambda: "前辈"
        await self.app.cmd_tavern(host)
        self.assertTrue(host.sent[0].startswith("【朝露公馆】共演 #"))
        quote = self.comp.Reply(id="answer", sender_id="bot", message_str=host.sent[0])
        join = self.ev("我推门进来", quote, sender="b", mid="door", direct=True)
        join.unified_msg_origin = old.unified_msg_origin
        join.get_sender_name = lambda: "前辈"
        await self.receive(join)
        args = self.ctx.llm_generate.await_args.kwargs
        self.assertIn("玩家1（前辈）：星庇所屋顶", str(args["contexts"]))
        self.assertIn("玩家2（前辈）：我推门进来", args["prompt"])
        self.assertNotIn("私人雪山", str(args))
        self.assertIn("多人共演", args["system_prompt"])
        self.assertTrue(join.block and join.stopped)

        alias = self.ev("公馆 加入 心夏", sender="c", mid="alias", direct=True)
        await self.app.cmd_tavern(alias)
        self.assertIn("心夏", alias.sent[0])
        by_id = self.ev("晚上好", self.comp.Reply(id="door", sender_id="b"), sender="c", mid="reply")
        await self.receive(by_id)
        args = self.ctx.llm_generate.await_args.kwargs
        self.assertIn("玩家3（心夏）：晚上好", args["prompt"])
        self.assertIn("我推门进来", str(args["contexts"]))
        self.assertEqual(len(args["contexts"]), 4)
        self.assertFalse(self.app.social.rooms)
        self.assertFalse(any(self.app.memory.stats(join.unified_msg_origin).values()))
        other = self.ev("rp 另一间房", sender="d", mid="outside", direct=True)
        other.get_group_id = lambda: "different"
        other.unified_msg_origin = "demo:GroupMessage:different"
        await self.app.cmd_tavern(other)
        self.assertFalse(self.ctx.llm_generate.await_args.kwargs["contexts"])

        leave = self.ev("rp 退出", sender="b", mid="bye")
        leave.unified_msg_origin = old.unified_msg_origin
        await self.app.cmd_tavern(leave)
        back = self.ev("rp 继续旅行", sender="b", mid="resume")
        back.unified_msg_origin = old.unified_msg_origin
        await self.app.cmd_tavern(back)
        args = self.ctx.llm_generate.await_args.kwargs
        self.assertIn("私人雪山", str(args["contexts"]))
        self.assertNotIn("热茶", str(args))
        await self.receive(self.ev("普通聊天", mid="ordinary"))
        self.assertTrue(self.app.social.rooms)

    async def test_ensemble_host_transfer_restart_and_old_quotes(self):
        self.app.cfg["tavern_provider_id"] = "local"
        opening = self.ev("公馆 共演 海边", sender="a", mid="begin")
        await self.app.cmd_tavern(opening)
        await self.app.cmd_tavern(self.ev("rp 我递给你贝壳", sender="b", mid="shell"))
        self.assertIn("海边", str(self.ctx.llm_generate.await_args.kwargs["contexts"]))
        for action in ("结束", "重开 雪地", "共演 其他"):
            denied = self.ev("rp " + action, sender="b")
            await self.app.cmd_tavern(denied)
            self.assertTrue(denied.sent)
        self.assertEqual(self.ctx.llm_generate.await_count, 2)
        transfer = self.ev("rp 退出", sender="a")
        await self.app.cmd_tavern(transfer)
        self.assertIn("主持是玩家2", transfer.sent[0])
        await self.app.cmd_tavern(self.ev("rp 重开 雪地", sender="b"))
        self.assertFalse(self.ctx.llm_generate.await_args.kwargs["contexts"])
        for quote in (
            self.comp.Reply(id="old", sender_id="bot", message_str=opening.sent[0]),
            self.comp.Reply(id="shell", sender_id="b"),
        ):
            stale = self.ev("之前的场景", quote, sender="c")
            await self.receive(stale)
            self.assertTrue(stale.stopped)
            self.assertIn("已结束", stale.sent[0])
        self.assertEqual(self.ctx.llm_generate.await_count, 3)
        admin = self.ev("公馆 结束", sender="admin")
        admin.is_admin = lambda: True
        await self.app.cmd_tavern(admin)
        self.assertFalse(self.app.tavern.scenes)

    async def test_ensemble_serializes_turns_and_cancels_waiters_on_end(self):
        self.app.cfg["tavern_provider_id"] = "local"
        started, release = asyncio.Event(), asyncio.Event()
        calls = []

        async def reply(**args):
            calls.append(args)
            if len(calls) in (1, 3):
                started.set()
                await release.wait()
            return NS(completion_text=f"第{len(calls)}句")

        self.ctx.llm_generate.side_effect = reply
        host = self.ev("rp 共演 屋顶", sender="a", mid="roof")
        guest = self.ev("rp 我来了", sender="b", mid="door")
        first = asyncio.create_task(self.app.cmd_tavern(host))
        await asyncio.wait_for(started.wait(), 2)
        second = asyncio.create_task(self.app.cmd_tavern(guest))
        await asyncio.sleep(0)
        self.assertEqual(len(calls), 1)
        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), 2)
        self.assertIn("第1句", str(calls[1]["contexts"]))
        self.assertIn("第2句", guest.sent[0])
        release.clear()
        started.clear()
        current = self.ev("rp 继续", sender="b")
        waiting = self.ev("rp 等一下", sender="c")
        third = asyncio.create_task(self.app.cmd_tavern(current))
        await asyncio.wait_for(started.wait(), 2)
        fourth = asyncio.create_task(self.app.cmd_tavern(waiting))
        await asyncio.sleep(0)
        await self.app.cmd_tavern(self.ev("rp 结束", sender="a"))
        await asyncio.wait_for(asyncio.gather(third, fourth), 2)
        self.assertEqual(len(calls), 3)
        self.assertFalse(current.sent or waiting.sent or self.app.tavern.scenes)

    async def test_tavern_private_session_limits_history_and_passes_other_commands(self):
        def private(text):
            e = self.ev(text, direct=True)
            e.unified_msg_origin = "demo:FriendMessage:one"
            e.get_group_id = lambda: ""
            return e

        self.app.cfg["tavern_provider_id"] = "local"
        await self.app.cmd_tavern(self.ev("rp 在群里接戏", direct=True))
        casual = private("私聊")
        await self.app.read_room(casual)
        self.assertFalse(casual.is_stopped())
        await self.app.cmd_tavern(private("公馆 开始 车站等人"))
        self.assertEqual(self.ctx.llm_generate.await_args.kwargs["contexts"], [])
        status = private("xh_status")
        status.set_extra("handlers_parsed_params", {"cmd_status": {}})
        await self.app.read_room(status)
        self.assertFalse(status.is_stopped())
        for n in range(14):
            await self.app.read_room(private(f"第{n}辆车进站了"))
        args = self.ctx.llm_generate.await_args.kwargs
        self.assertEqual(len(args["contexts"]), 24)
        self.assertIn("车站等人", args["prompt"])
        self.assertNotIn("在群里接戏", str(args))
        await self.app.cmd_tavern(private("公馆 重开 星庇所"))
        args = self.ctx.llm_generate.await_args.kwargs
        self.assertEqual(args["contexts"], [])
        self.assertNotIn("车站等人", args["prompt"])
        await self.app.cmd_tavern(private("公馆 退出"))
        after = private("退出后")
        await self.app.read_room(after)
        self.assertFalse(after.is_stopped())

    async def test_tavern_exit_cancels_pending_turn_and_suppresses_late_answer(self):
        self.app.cfg["tavern_provider_id"] = "local"
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def generate(**kw):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                return NS(completion_text="迟到的回答")

        self.ctx.llm_generate.side_effect = generate
        first = self.ev("公馆 开始 出发", direct=True)
        pending = asyncio.create_task(self.app.cmd_tavern(first))
        await asyncio.wait_for(started.wait(), 2)
        busy = self.ev("rp 另一句", direct=True)
        await self.app.cmd_tavern(busy)
        self.assertIn("稍等", busy.sent[0])
        self.ctx.llm_generate.assert_awaited_once()
        await self.app.cmd_tavern(self.ev("rp 退出", direct=True))
        await asyncio.wait_for(pending, 2)
        self.assertTrue(cancelled.is_set() and first.is_stopped())
        self.assertFalse(first.sent)
        self.assertFalse(self.app.tavern.scenes)

    async def test_manor_answers_to_its_former_name_and_leaves_lore_questions_alone(self):
        tree = ast.parse((Path(self.folder.name) / PLUGIN_ID / "main.py").read_text("utf8"))
        handler = next(n for n in ast.walk(tree) if getattr(n, "name", "") == "cmd_tavern")
        command = handler.decorator_list[0]
        alias = next(k.value for k in command.keywords if k.arg == "alias")
        names = {ast.literal_eval(command.args[0]), *ast.literal_eval(alias)}
        self.assertEqual(names, {"朝露公馆", "公馆", "酒馆", "rp"})
        self.app.cfg["tavern_provider_id"] = "local"
        # Whatever the command was called, a quote of it or of its answer stays out of the group's record.
        quotes = [f"/{name} 开始 一场旧戏" for name in sorted(names)]
        quotes += ["【酒馆】\n从前的一句台词", "【朝露公馆】\n一句台词", "【酒馆】共演 #A1B2C3\n从前的共演"]
        for n, said in enumerate(quotes):
            quote = self.comp.Reply(id=f"old{n}", sender_id="bot", message_str=said)
            e = self.ev("接着说", quote, mid=f"quote{n}", direct=True)
            await self.receive(e)
            self.assertTrue(e.is_stopped(), said)
        self.assertTrue(e.sent[0].startswith("【朝露公馆】\n引用的共演已结束"))
        self.assertFalse(any(self.app.memory.stats(e.unified_msg_origin).values()))
        self.ctx.llm_generate.assert_not_called()

        # The manor is a place in the lore as well. Without a slash, its name asks about the place.
        for n, text in enumerate(("朝露公馆", "朝露公馆 是谁家的")):
            ask = self.ev(text, mid=f"ask{n}", direct=True)
            ask.set_extra("handlers_parsed_params", {"cmd_tavern": {}})
            await self.app.cmd_tavern(ask)
            self.assertFalse(ask.sent or ask.is_stopped() or ask.get_extra("_xh_extension"))
            await self.receive(ask)
        self.assertEqual(self.app.memory.stats(ask.unified_msg_origin)["messages"], 2)
        slash = self.ev("/朝露公馆", mid="slash", direct=True)
        slash.message_str = "朝露公馆"
        await self.app.cmd_tavern(slash)
        self.assertIn("尚未开场", slash.sent[0])
        start = self.ev("朝露公馆 共演 海边", mid="start", direct=True)
        await self.app.cmd_tavern(start)
        self.assertRegex(start.sent[0], r"^【朝露公馆】共演 #[0-9A-F]{6}\n")

    async def test_tavern_unavailable_or_failed_stays_out_of_ordinary_chat(self):
        disabled = self.ev("rp 开始", direct=True)
        await self.app.cmd_tavern(disabled)
        self.assertIn("本地聊天模型", disabled.sent[0])
        self.app.cfg["tavern_provider_id"] = "local"
        self.restrictions.return_value = {"provider_settings.enable": False}
        denied = self.ev("rp 开始", direct=True)
        await self.app.cmd_tavern(denied)
        self.assertTrue(denied.is_stopped() and denied.block)
        self.ctx.llm_generate.assert_not_awaited()
        self.restrictions.return_value = {}
        self.ctx.llm_generate.side_effect = TimeoutError("private")
        failure = self.ev("rp 开始", direct=True)
        await self.app.cmd_tavern(failure)
        self.assertTrue(failure.is_stopped() and failure.block)
        self.assertNotIn("private", failure.sent[0])
        self.assertFalse(self.app.tavern.scenes)
        self.ctx.llm_generate.assert_awaited_once()
        self.ctx.get_current_chat_provider_id.assert_not_awaited()

    async def test_settings_from_before_the_groups_are_kept(self):
        class Config(dict):
            schema = self.config
            saved = False

            def save_config(self):
                self.saved = True

        cfg = Config()
        for key, spec in self.config.items():
            cfg[key] = (
                {name: copy.deepcopy(item["default"]) for name, item in spec["items"].items()}
                if spec["type"] == "object" else copy.deepcopy(spec["default"])
            )
        cfg.update(tavern_provider_id="local/rp", tavern_novel_dir="my-library")
        flat = settings(cfg)
        self.assertTrue(cfg.saved)
        self.assertEqual(cfg["tavern"]["tavern_provider_id"], "local/rp")
        self.assertEqual(cfg["tavern"]["tavern_novel_dir"], "my-library")
        self.assertEqual(cfg["tavern"]["tavern_readers"], [])
        self.assertEqual((flat["tavern_provider_id"], flat["tavern_novel_dir"]), ("local/rp", "my-library"))
        self.assertEqual(settings(cfg), flat)


class Papers(unittest.TestCase):
    """The manor keeps its own documents. The shared ones stay as the public edition has them."""

    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_settings_table_repeats_the_form(self):
        home = self.read("extensions/library/README.md")
        group = json.loads(self.read("extensions/library/config.json"))["tavern"]
        self.assertIn(f"「{group['description']}」", home)
        for key, item in group["items"].items():
            row = re.search(rf"^\| .+ \| `{key}` \| .+ \|$", home, re.M)
            self.assertIsNotNone(row, f"公馆首页的设置表里没有 {key}")
            for text in (f"| {item['description']} | `{key}` |", item["hint"]):
                self.assertIn(text, row[0], f"公馆首页的 {key} 和配置页写的不一样")

    def test_install_steps_name_the_current_package(self):
        home = self.read("extensions/library/README.md")
        self.assertEqual(set(re.findall(rf"{PLUGIN_ID}-(v[\d.]+)-rp\.zip", home)), {VERSION})
        self.assertIn("「从文件安装」", home)

    def test_shared_documents_leave_the_manor_out(self):
        notice, _, home = self.read("README.md").partition('<div align="center">')
        self.assertIn("(extensions/library/README.md)", notice)
        shared = {name: self.read(name) for name in ("CONTRIBUTING.md", "CHANGELOG.md", "design/system/README.md")}
        shared.update({f"docs/{p.name}": p.read_text(encoding="utf-8") for p in (ROOT / "docs").glob("*.md")})
        for name, text in {"README.md": home, **shared}.items():
            for word in ("/公馆", "tavern_", "RP 版", "RP 特别版", "-rp.zip"):
                self.assertNotIn(word, text, f"{name} 写到了公馆（{word}），请写进 extensions/library/")

    def test_a_changed_manual_has_the_site_published_again(self):
        manual, site = (self.read(f".github/workflows/{name}.yml") for name in ("manual", "pages"))
        self.assertIn("branches: [rp]", manual)
        guide = re.search(r"paths: \[(.+)\]", manual)[1]
        self.assertTrue((ROOT / guide).is_file())
        self.assertIn(f"FETCH_HEAD:{guide} ", site)
        self.assertIn("gh workflow run pages.yml --ref main ", manual)
        self.assertIn("\n  workflow_dispatch:\n", site)
