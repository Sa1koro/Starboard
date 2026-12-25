"""Replay the installed ZIP through AstrBot's group handlers, without network I/O."""

import ast
import asyncio
import importlib
import json
import re
import sys
import tempfile
import time
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from tools.package_plugin import PLUGIN_ID, build


class Event:
    unified_msg_origin = "demo:GroupMessage:room"
    session_id = "room"
    result = None
    block = False
    stopped = False

    def __init__(self, comp, text, *other, mid="msg", direct=False, sender="one"):
        self.chain = [comp.Plain(text=text), *other]
        self.message_str = text
        self.message_obj = NS(message_id=mid)
        self.is_at_or_wake_command = direct
        self.sender = sender
        self.extra = {}
        self.sent = []

    def get_group_id(self):
        return "room"

    def get_platform_id(self):
        return self.unified_msg_origin.partition(":")[0]

    def is_admin(self):
        return False

    def get_sender_id(self):
        return self.sender

    def get_sender_name(self):
        return self.sender

    def get_self_id(self):
        return "bot"

    def get_messages(self):
        return self.chain

    def get_result(self):
        return self.result

    def is_stopped(self):
        return self.stopped

    def stop_event(self):
        self.stopped = True

    async def send(self, result):
        self.sent.append(result)

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value

    def should_call_llm(self, value):
        self.block = value

    def request_llm(self, **kw):
        return NS(
            **kw,
            contexts=[],
            extra_user_content_parts=[],
            system_prompt="",
            image_urls=[],
            func_tool=None,
        )

    def plain_result(self, text):
        return text


def guidance(req):
    """The instructions of this turn. They are the last text of the current message."""
    last = [p for p in req.extra_user_content_parts if p["type"] == "text"][-1]
    assert last["_no_save"] and last["text"].startswith("<turn_guidance>")
    return last["text"]


class Filters:
    EventMessageType = NS(GROUP_MESSAGE=1, PRIVATE_MESSAGE=2)
    PermissionType = NS(ADMIN=1)

    def __getattr__(self, k):
        return lambda *a, **kw: lambda handler: handler


class InstalledPlugin(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        target = Path(cls.folder.name)
        with zipfile.ZipFile(build(target)) as z:
            z.extractall(target)
        cls.config = json.loads(
            (target / PLUGIN_ID / "_conf_schema.json").read_text("utf8")
        )

    def setUp(self):
        work = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.object(sys, "path", [self.folder.name, *sys.path]))
        for key in list(sys.modules):
            if key.startswith((PLUGIN_ID, "astrbot.")):
                del sys.modules[key]

        def module(name, **kw):
            m = ModuleType(name)
            m.__path__ = []
            vars(m).update(kw)
            sys.modules[name] = m
            if "." in name:
                parent, attr = name.rsplit(".", 1)
                setattr(sys.modules[parent], attr, m)
            return m

        module("astrbot")
        module("astrbot.api", logger=Mock(), AstrBotConfig=dict)
        self.comp = module("astrbot.api.message_components")
        for k in ("Plain", "At", "AtAll", "Face", "Json", "Nodes", "Image", "Reply"):
            setattr(self.comp, k, type(k, (NS,), {}))
        module("astrbot.api.provider", LLMResponse=NS, ProviderRequest=NS)
        module(
            "astrbot.api.star",
            Star=type(
                "Star",
                (),
                {"__init__": lambda self, ctx: setattr(self, "context", ctx)},
            ),
            Context=object,
            StarTools=NS(get_data_dir=lambda _: work),
        )
        module("astrbot.api.web", json_response=lambda data: data)
        module("astrbot.api.event", filter=Filters(), AstrMessageEvent=Event)
        module("astrbot.core")
        module("astrbot.core.star")
        self.restrictions = AsyncMock(return_value={})
        module("astrbot.core.session_overrides", get_overrides=self.restrictions)
        self.cfg = {k: v["default"] for k, v in self.config.items()}
        self.cfg.update(
            smart_participation=True,
            chime_provider_id="draft",
            enable_anysearch=True,
            caption_only=True,
        )
        self.botcfg = {
            "provider_settings": {
                "enable": True,
                "default_image_caption_provider_id": "eyes",
            },
            "provider_ltm_settings": {
                "active_reply": {
                    "enable": True,
                    "method": "possibility_reply",
                    "possibility_reply": 0,
                    "whitelist": ["room"],
                }
            },
        }
        self.native = NS(raw_records={}, _record_ids={})
        self.ctx = NS(
            register_web_api=Mock(),
            get_config=lambda umo: self.botcfg,
            get_current_chat_provider_id=AsyncMock(return_value="chat"),
            conversation_manager=NS(
                get_curr_conversation_id=AsyncMock(return_value="dialogue"),
                get_conversation=AsyncMock(return_value=NS(cid="dialogue")),
            ),
            get_registered_star=lambda name: (
                NS(star_cls=NS(group_chat_context=self.native))
                if name == "astrbot"
                else None
            ),
            llm_generate=AsyncMock(
                return_value=NS(completion_text="那望远镜今晚归谁保管呀？")
            ),
        )
        lib = importlib.import_module(f"{PLUGIN_ID}.main")
        self.app = lib.XiaohuiCorePlugin(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)

    def ev(self, *a, **kw):
        return Event(self.comp, *a, **kw)

    async def receive(self, e):
        await self.app.read_room(e)
        await self.app.observe_group_message(e)

    async def direct(self, e, answer):
        await self.receive(e)
        self.assertFalse([s async for s in self.app.maybe_join(e)])
        req = e.request_llm(prompt=e.message_str, conversation=NS(cid="dialogue"))
        await self.app.on_llm_request(e, req)
        e.result = NS(chain=[self.comp.Plain(text=answer)], is_llm_result=lambda: True)
        await self.app.remember_speech(e)
        return req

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

    async def test_quoted_image_search_followup_and_retry(self):
        source = self.ev(
            "", self.comp.Image(file="not-a-local-path"), mid="image", sender="two"
        )
        u = source.unified_msg_origin
        self.native._record_ids[u] = ["right"]
        self.native.raw_records[u] = [
            "[sender/10:00:00]: [Image: 核电站 东2 仿星 四选三]"
        ]
        source.set_extra("_group_context_record_id", "right")
        await self.receive(source)
        self.assertGreater(source.get_extra("_xh_decision").delay, 0)
        reply = self.ev(
            "这个对吗",
            self.comp.Reply(id="image", sender_id="two", chain=[]),
            self.comp.At(qq="bot"),
            direct=True,
        )
        req = await self.direct(reply, "图上说核电站东2和仿星互斥。")
        self.assertTrue(source.get_extra("_xh_gate").is_set())
        self.assertIn("四选三", str(req.extra_user_content_parts))
        self.assertNotIn("未取得", str(req.extra_user_content_parts))
        self.assertIn("邀请", guidance(req))
        q = "去搜刷新机制数据进行对比"
        next_msg = self.ev(q, mid="next")
        await self.receive(next_msg)
        flow = self.app.maybe_join(next_msg)
        turn = await anext(flow)
        self.assertEqual(turn.conversation.cid, "dialogue")
        await self.app.on_llm_request(next_msg, turn)
        self.assertEqual(next_msg.get_extra("_xh_search_reason"), "missing")
        self.assertIn("未能核实", guidance(turn))
        self.assertNotIn("没有可用的搜索工具", guidance(turn))
        dup = self.ev(q, self.comp.Reply(id="x", sender_id="bot"), direct=True)
        await self.receive(dup)
        self.assertTrue(dup.block)
        next_msg.result = NS(
            chain=[self.comp.Plain(text="这次没查到。")],
            is_llm_result=lambda: False,
            result_content_type=NS(name="STREAMING_FINISH"),
        )
        self.assertFalse([r async for r in flow])
        await self.app.on_decorating_result(next_msg)
        self.assertEqual(self.app.social.windows[u][-1].remaining, 1)
        self.assertEqual(self.app.metrics.group(u).counts["followups"], 1)
        self.ctx.llm_generate.assert_not_awaited()

    async def test_story_reaction_and_night_banter(self):
        original = self.ev(
            "星庇所屋顶是最佳天文观测点吗", self.comp.At(qq="bot"), direct=True
        )
        req = await self.direct(original, "屋顶是第二好的，前辈。")
        self.assertEqual(original.get_extra("_xiaohui_turn_mode"), "lore")
        self.assertIn("第二好", guidance(req))
        follow = self.ev("终于成为满级卡拉彼丘世界观考古专家了😭", mid="next")
        await self.receive(follow)
        replies = [v async for v in self.app.maybe_join(follow)]
        self.assertEqual(len(replies), 1)
        await self.app.on_llm_request(follow, replies[0])
        self.assertIn("守护最好的卡丘", guidance(replies[0]))
        self.assertEqual(follow.get_extra("_xiaohui_turn_mode"), "casual")
        night = self.ev("晚上想和我干什么", self.comp.At(qq="bot"), direct=True)
        self.app.social.rooms[night.unified_msg_origin].theme_until = 0
        req = await self.direct(night, "一起去观星吧。")
        self.assertIn("屋顶观星", guidance(req))
        req = await self.direct(
            self.ev("晚上想和我干什么", direct=True), "这回轮到你安排啦。"
        )
        self.assertNotIn("屋顶观星", guidance(req))

    async def test_non_streaming_is_scoped_to_the_selected_group_provider(self):
        self.app.cfg["non_streaming_provider_id"] = "chat"
        direct = self.ev("今天想吃什么", direct=True)
        await self.direct(direct, "想一起吃个冰淇淋吗？")
        self.assertIs(direct.get_extra("enable_streaming"), False)
        follow = self.ev("要", mid="continue")
        await self.receive(follow)
        self.assertIs(follow.get_extra("enable_streaming"), False)
        self.assertEqual(len([r async for r in self.app.maybe_join(follow)]), 1)
        other = self.ev("换个模型", mid="other", direct=True)
        other.set_extra("selected_provider", "other")
        other.set_extra("enable_streaming", True)
        await self.receive(other)
        self.assertIs(other.get_extra("enable_streaming"), True)

    async def test_non_streaming_draft_skips_incompatible_stream(self):
        self.app.cfg.update(allow_independent_chime=True, non_streaming_provider_id="draft")
        self.ctx.get_provider_by_id = Mock(side_effect=AssertionError("stream opened"))
        event = self.ev("这张风景图在哪里拍的", mid="photo")
        await self.receive(event)
        event.set_extra("_xh_decision", replace(event.get_extra("_xh_decision"), delay=0.001))
        replies = [r async for r in self.app.maybe_join(event)]
        self.assertEqual(replies, ["那望远镜今晚归谁保管呀？"])
        self.ctx.llm_generate.assert_awaited_once()
        self.ctx.get_provider_by_id.assert_not_called()

    async def test_draft_is_not_delivery_and_binding_is_explicit(self):
        e = self.ev("这个片子怎么拍的", mid="share")
        await self.receive(e)
        e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001))
        self.assertFalse([a async for a in self.app.maybe_join(e)])
        self.ctx.llm_generate.assert_not_called()
        self.app.cfg["allow_independent_chime"] = True
        e = self.ev("这张风景图在哪里拍的", mid="share2")
        await self.receive(e)
        e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001))
        result = [a async for a in self.app.maybe_join(e)]
        self.assertEqual(len(result), 1)
        self.assertEqual(
            self.ctx.llm_generate.await_args.kwargs["chat_provider_id"], "draft"
        )
        data = await self.app.get_observatory()
        self.assertEqual(data["groups"][0]["counts"]["requests"], 1)
        self.assertEqual(data["groups"][0]["counts"]["posted"], 0)
        self.assertFalse(self.app.social.windows)
        e.result = NS(
            chain=[self.comp.Plain(text=result[0])], is_llm_result=lambda: False
        )
        await self.app.remember_speech(e)
        snapshot = await self.app.get_observatory()
        self.assertEqual(snapshot["groups"][0]["counts"]["posted"], 1)
        self.assertNotIn("风景图", str(snapshot))
        self.assertNotIn(e.unified_msg_origin, str(snapshot))
        self.assertEqual(self.app.social.windows[e.unified_msg_origin][-1].sender, "one")
        # The draft used the last hourly slot. A reply to it is still a normal turn.
        self.app.social.hourly = 1
        follow = self.ev("要", mid="answer")
        await self.receive(follow)
        requests = [a async for a in self.app.maybe_join(follow)]
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].conversation.cid, "dialogue")
        await self.app.on_llm_request(follow, requests[0])
        self.assertTrue(any(
            p.get("_no_save") and result[0] in p.get("text", "")
            for p in requests[0].extra_user_content_parts
        ))
        self.ctx.llm_generate.assert_awaited_once()

    async def test_parallel_followups_and_new_participant(self):
        social = self.app.social
        social.planner.mode = "llm"
        social.planner.provider = "tiny"
        await self.direct(self.ev("今晚跑推理", direct=True), "怕是连做梦都在跑推理了吧？")
        await self.receive(self.ev("额度更多😂", sender="two", mid="aside"))
        await self.direct(self.ev("吃啥", direct=True, sender="two", mid="other"), "去吃冰淇淋？")
        self.ctx.llm_generate.return_value = NS(completion_text="continue")
        follow = self.ev("你怎么知道我做的梦", mid="dream")
        await self.receive(follow)
        reqs = [v async for v in self.app.maybe_join(follow)]
        self.assertEqual(len(reqs), 1)
        await self.app.on_llm_request(follow, reqs[0])
        self.assertIn("做梦都在跑推理", str(reqs[0].extra_user_content_parts))
        self.assertEqual(len(social.windows[follow.unified_msg_origin]), 2)
        join = self.ev("那我呢？", mid="join", sender="three")
        await self.receive(join)
        self.assertTrue(join.get_extra("_xh_join"))
        self.assertTrue(join.get_extra("_xh_review"))
        self.assertEqual(len([r async for r in self.app.maybe_join(join)]), 1)
        self.assertIn("冰淇淋", self.ctx.llm_generate.await_args.kwargs["prompt"])
        self.assertIn("新群友", self.ctx.llm_generate.await_args.kwargs["prompt"])
        other = self.ev("那我呢？", self.comp.At(qq="two"), sender="four", mid="elsewhere")
        await self.receive(other)
        self.assertFalse(other.get_extra("_xh_previous"))
        self.assertFalse(social.rooms[follow.unified_msg_origin].attempts)

    async def test_review_links_the_selected_exchange_until_it_is_deleted(self):
        await self.app.terminate()
        self.cfg.update(enable_review=True, review_groups=["room"], reviewers=["owner"])
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        self.app.social.planner.mode = "llm"
        self.app.social.planner.provider = "tiny"
        store = self.app.journal.store
        await self.direct(self.ev("今晚跑推理", direct=True), "连做梦都在推理呀，编号123456789")
        await self.direct(self.ev("晚饭吃什么", sender="two", mid="meal", direct=True), "来碗热汤面？")
        group = store.handle("owner", {"action": "groups"})["groups"][0]["id"]

        def review(action, **args):
            result = store.handle("owner", dict(action=action, group=group, **args))
            self.assertTrue(result["ok"], result)
            return result

        follow = self.ev("你怎么知道我做的梦", mid="dream")
        await self.receive(follow)
        self.ctx.llm_generate.return_value = NS(completion_text="continue")
        self.assertEqual(len([r async for r in self.app.maybe_join(follow)]), 1)
        join = self.ev("那我呢？", mid="join", sender="three")
        await self.receive(join)
        self.ctx.llm_generate.return_value = NS(completion_text="pass")
        self.assertFalse([r async for r in self.app.maybe_join(join)])

        rows = {item["text"]: item for item in review("list")["items"]}
        def detail(text):
            return review("detail", id=rows[text]["id"])["item"]

        selected = detail("你怎么知道我做的梦")
        self.assertEqual(selected["previous"], {
            "nickname": "one", "text": "今晚跑推理", "reply": "连做梦都在推理呀，编号[隐去]",
        })
        self.assertNotIn("previous_id", selected)
        self.assertNotIn("previous", rows["你怎么知道我做的梦"])
        self.assertEqual(detail("那我呢？")["kind"], "silent")
        self.assertEqual(detail("那我呢？")["previous"]["reply"], "来碗热汤面？")
        before = rows["今晚跑推理"]
        review("delete", id=before["id"], revision=before["revision"])
        self.assertNotIn("previous", detail("你怎么知道我做的梦"))
        self.assertNotIn("previous", detail("晚饭吃什么"))

    async def test_fp8_keeps_original_target_through_wait_judgment_and_draft(self):
        self.app.cfg["allow_independent_chime"] = True
        self.app.social.planner.mode = "llm"
        self.app.social.planner.provider = "tiny"
        e = self.ev("FP8不是更慢吗？", mid="fp8")
        e.chain_result = lambda chain: chain
        await self.receive(e)
        d = e.get_extra("_xh_decision")
        self.assertEqual(d.action, "unanswered")
        e.set_extra("_xh_decision", replace(d, delay=0.001))
        await self.receive(self.ev("有人打排位吗？", sender="two", mid="game"))

        async def respond(**kw):
            if kw["chat_provider_id"] == "tiny":
                await self.receive(self.ev("今晚吃啥？", sender="four", mid="food"))
                return NS(completion_text="help")
            self.assertIn("FP8", kw["prompt"])
            self.assertNotIn("排位", kw["prompt"])
            await self.receive(self.ev("老版本么", sender="three", mid="aside"))
            return NS(completion_text="前辈用的哪张卡呀？")

        self.ctx.llm_generate.side_effect = respond
        replies = [v async for v in self.app.maybe_join(e)]
        self.assertEqual(len(replies), 1)
        self.assertEqual(replies[0][0].id, "fp8")
        self.assertEqual(replies[0][1].text, "前辈用的哪张卡呀？")
        self.assertEqual(self.ctx.llm_generate.await_count, 2)
        self.assertEqual(len(self.app.social.rooms[e.unified_msg_origin].attempts), 1)

    async def test_answered_question_finishes_draft_before_review_veto(self):
        self.app.cfg["allow_independent_chime"] = True
        self.app.social.planner.mode = "llm"
        self.app.social.planner.provider = "tiny"
        event = self.ev("这座山几点开放？")
        await self.receive(event)
        event.set_extra("_xh_decision", replace(event.get_extra("_xh_decision"), delay=0.001))

        async def answer(**kw):
            if kw["chat_provider_id"] == "draft":
                await self.receive(self.ev("山门早上八点开", mid="ans", sender="two"))
                return NS(completion_text="早上八点就能进去了哦。")
            return NS(completion_text="pass" if "草稿" in kw["prompt"] else "help")

        self.ctx.llm_generate.side_effect = answer
        self.assertEqual([v async for v in self.app.maybe_join(event)], [])
        self.assertEqual(event.get_extra("_xh_review_skip"), "resolved")
        self.assertIn("早上八点", event.get_extra("_xh_review_draft"))
        self.assertEqual(self.ctx.llm_generate.await_count, 3)

    async def test_same_speaker_returns_to_an_older_topic_during_cooldown(self):
        self.app.social.planner.mode = "llm"
        self.app.social.planner.provider = "tiny"
        await self.direct(self.ev("配额快过期了", direct=True), "连做梦都在跑推理吧？")
        await self.direct(self.ev("晚饭呢", direct=True, mid="new"), "你想吃什么？")
        await self.receive(self.ev("额度更多", mid="aside", sender="other"))
        event = self.ev("你怎么知道我做的梦", mid="dream")
        await self.receive(event)
        self.assertIn("做梦", event.get_extra("_xh_previous").reply)
        self.assertEqual(len([r async for r in self.app.maybe_join(event)]), 1)
        self.ctx.llm_generate.assert_not_called()

    async def test_uncertain_join_while_others_chat_keeps_the_original_window(self):
        planner = self.app.social.planner
        planner.mode = "llm"
        planner.provider = "tiny"
        await self.direct(self.ev("今天吃什么", direct=True), "想吃冰淇淋吗？")
        join = self.ev("那我呢？", sender="two", mid="join")
        await self.receive(join)

        async def decide(**kwargs):
            await self.receive(self.ev("排位开了", sender="three", mid="game"))
            return NS(completion_text="pass")

        self.ctx.llm_generate.side_effect = decide
        self.assertFalse([r async for r in self.app.maybe_join(join)])
        original = self.ev("要", mid="yes")
        await self.receive(original)
        self.assertEqual(len([r async for r in self.app.maybe_join(original)]), 1)
        self.assertEqual(original.get_extra("_xh_previous").remaining, 2)

    async def test_late_caption_can_cross_an_aside_without_including_it(self):
        photo = self.ev("这张照片在哪儿拍的？", self.comp.Image(file="no"), mid="photo")
        await self.app.read_room(photo)
        # Even if observation selects the aside, let the earlier photo finish.
        with patch("random.random", return_value=0):
            await self.receive(self.ev("我刚回家", mid="aside", sender="two"))
        self.app.social.observe_image(photo, "照片里有人站在天台看流星雨")
        gate = photo.get_extra("_xh_gate")
        self.assertEqual(gate.target.mid, "photo")
        self.assertEqual(gate.distance, 1)
        self.assertIn("流星雨", gate.prompt)
        self.assertNotIn("刚回家", gate.prompt)
        self.assertEqual(self.app.social.rooms[photo.unified_msg_origin].lines[-1].mid, "aside")

    async def test_ambiguous_short_choice_is_reviewed_with_the_actual_question(self):
        self.app.social.planner.mode = "llm"
        self.app.social.planner.provider = "tiny"
        await self.direct(self.ev("帮我挑个冰淇淋", direct=True), "想吃哪种口味？")
        self.ctx.llm_generate.return_value = NS(completion_text="continue")
        event = self.ev("巧克力的", mid="choice")
        await self.receive(event)
        self.assertEqual(len([a async for a in self.app.maybe_join(event)]), 1)
        prompt = self.ctx.llm_generate.await_args.kwargs["prompt"]
        self.assertIn("想吃哪种口味", prompt)
        self.assertIn("巧克力的", prompt)
        self.assertFalse(self.app.social.rooms[event.unified_msg_origin].attempts)

    async def test_first_greeting_opens_a_real_conversation_only_on_reply(self):
        manager = self.ctx.conversation_manager
        manager.get_curr_conversation_id.side_effect = [None, None, "dialogue"]
        manager.new_conversation = AsyncMock(return_value="dialogue")
        greeting = self.ev("小绘在吗", mid="hello")
        await self.receive(greeting)
        texts = [text async for text in self.app.maybe_join(greeting)]
        greeting.result = NS(
            chain=[self.comp.Plain(text=texts[0])], is_llm_result=lambda: False
        )
        await self.app.remember_speech(greeting)
        manager.new_conversation.assert_not_awaited()
        event = self.ev("那你呢", mid="new")
        await self.receive(event)
        requests = [req async for req in self.app.maybe_join(event)]
        self.assertEqual(requests[0].conversation.cid, "dialogue")
        manager.new_conversation.assert_awaited_once_with(event.unified_msg_origin)

    async def test_review_tracks_drafts_delivery_and_isolates_private_data(self):
        await self.app.terminate()
        self.cfg.update(enable_review=True, review_groups=['room'], reviewers=['owner'],allow_independent_chime=True)
        self.app = type(self.app)(self.ctx,self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        store=self.app.journal.store
        self.assertTrue(store.enabled)
        web=sys.modules['astrbot.api.web']
        web.json_response=lambda body, **kw:body
        web.request=NS(username='owner',body=AsyncMock(return_value=b'{}'),json=AsyncMock(return_value={'action':'groups'}))
        await self.receive(self.ev('/private'))
        await self.receive(self.ev('bot echo',sender='bot'))
        self.assertEqual((await self.app.review_api())['groups'],[])
        e=self.ev('这张风景图在哪里拍的',mid='sample')
        await self.receive(e)
        e.set_extra('_xh_decision',replace(e.get_extra('_xh_decision'),delay=0.001))
        output=[text async for text in self.app.maybe_join(e)]
        grp=(await self.app.review_api())['groups'][0]['id']
        def query(action,**extra):
            data=store.handle('owner',dict(action=action,group=grp,**extra))
            self.assertTrue(data['ok'],data)
            return data
        row=query('list')['items'][0]
        self.assertEqual(row['reply'],'')
        detail=query('detail',id=row['id'])['item']
        self.assertEqual(detail['model'],'draft')
        self.assertIn('风景图',detail['evidence'])
        self.assertEqual(detail['draft'],output[0])
        self.assertIn('候选得分',detail['decision'])
        e.result=NS(chain=[self.comp.Plain(text=output[0])],is_llm_result=lambda:False)
        await self.app.remember_speech(e)
        await self.app.remember_speech(e)
        self.assertEqual(query('list',kind='chime')['total'],1)
        ask=self.ev('星绘技能怎么用',direct=True,mid='ask')
        await self.receive(ask)
        req=ask.request_llm(prompt=ask.message_str,conversation=NS(cid='test'))
        await self.app.on_llm_request(ask,req)
        await self.app.on_llm_response(ask,NS(completion_text='这是回答',raw_completion=NS(model='exact'),reasoning_content='do-not-log'))
        ask.result=NS(chain=[self.comp.Plain(text='最终回答')],is_llm_result=lambda:True)
        await self.app.remember_speech(ask)
        final=query('list',kind='direct')['items'][0]
        self.assertEqual((final['model'],final['reply']),('exact','最终回答'))
        self.assertNotIn('do-not-log',str(query('detail',id=final['id'])))
        public=await self.app.get_observatory()
        self.assertTrue(public['review_enabled'])
        self.assertNotIn('风景图',str(public))
        web.request.username='api_key:untrusted'
        self.assertFalse((await self.app.review_api())['ok'])

    async def test_review_keeps_time_and_tokens_of_each_step(self):
        await self.app.terminate()
        self.cfg.update(
            enable_review=True, review_groups=["room"], reviewers=["owner"],
            allow_independent_chime=True, planner_mode="llm", planner_provider_id="tiny",
        )
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        store = self.app.journal.store

        def detail(text):
            room = store.handle("owner", {"action": "groups"})["groups"][0]["id"]
            row = store.handle("owner", {"action": "list", "group": room, "q": text})["items"][0]
            return store.handle("owner", {"action": "detail", "group": room, "id": row["id"]})["item"]

        async def candidate(text, mid):
            e = self.ev(text, mid=mid)
            await self.receive(e)
            e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001, score=0.99, busy=False))
            return e, [said async for said in self.app.maybe_join(e)]

        # A planner that fails: the kind of failure is kept, its message is not.
        self.ctx.llm_generate.side_effect = RuntimeError(
            "Error code: 429 - insufficient_quota for sk-abcdef123456 at https://host.example/v1"
        )
        _, said = await candidate("这张风景图在哪里拍的", "one")
        self.assertFalse(said)
        item = detail("风景图")
        self.assertEqual(item["decision"]["未发原因"], "判断失败")
        self.assertEqual(item["trace"]["planner"]["fault"], "额度用完")
        self.assertEqual(set(item["trace"]), {"views", "planner"})
        for secret in ("abcdef", "host.example", "insufficient"):
            self.assertNotIn(secret, str(item))

        # She waits, the planner agrees, she drafts and speaks.
        async def answer(**kw):
            planner = kw["chat_provider_id"] == "tiny"
            usage = NS(input_other=300 if planner else 900, input_cached=0, output=2 if planner else 30)
            return NS(completion_text="help" if planner else "山顶那边日出好看呀。",
                      usage=usage, raw_completion={"model": "judge" if planner else "served"})

        self.ctx.llm_generate.side_effect = answer
        e, said = await candidate("有人知道这座山几点开放吗", "two")
        self.assertEqual(len(said), 1, e.extra)
        e.result = NS(chain=[self.comp.Plain(text=said[0])], is_llm_result=lambda: False)
        await self.app.remember_speech(e)
        item = detail("几点开放")
        self.assertEqual(item["kind"], "chime")
        self.assertEqual(item["model"], "served")
        self.assertEqual(item["mode"], "casual")
        self.assertEqual(item["decision"]["配置模型"], "draft")
        self.assertEqual(item["decision"]["模型依据"], "供应商返回")
        self.assertEqual(set(item["trace"]), {"views", "planner", "requests", "posted"})
        self.assertEqual(item["trace"]["planner"]["tokens"], 302)
        self.assertEqual(item["trace"]["requests"]["tokens"], 930)
        self.assertNotIn("[隐去]", item["prompt_version"])

        # Someone calls her: the answer and its delivery are timed, waiting is not.
        ask = self.ev("星绘技能怎么用", direct=True, mid="ask")
        await self.receive(ask)
        req = ask.request_llm(prompt=ask.message_str, conversation=NS(cid="test"))
        await self.app.on_llm_request(ask, req)
        usage = NS(input_other=100, input_cached=5000, output=40)
        await self.app.on_llm_response(ask, NS(completion_text="这是回答", usage=usage))
        ask.result = NS(chain=[self.comp.Plain(text="这是回答")], is_llm_result=lambda: True)
        await self.app.remember_speech(ask)
        item = detail("技能怎么用")
        self.assertEqual(set(item["trace"]), {"requests", "send"})
        self.assertEqual(item["trace"]["requests"]["tokens"], 5140)

    async def test_interrupted_stream_keeps_only_visible_draft_in_review(self):
        await self.app.terminate()
        self.cfg.update(
            enable_review=True, review_groups=["room"], reviewers=["owner"],
            allow_independent_chime=True,
        )
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        store = self.app.journal.store
        blocked = asyncio.Event()
        stopped = asyncio.Event()

        async def stream(**kw):
            self.assertFalse(kw["persist"])
            try:
                yield NS(is_chunk=True, completion_text="", reasoning_content="private")
                yield NS(is_chunk=True, completion_text="<thi")
                yield NS(is_chunk=True, completion_text="nk>hidden</think>先看下")
                yield NS(is_chunk=True, completion_text="末班车", usage=NS(input_other=50, output=4))
                blocked.set()
                await asyncio.Event().wait()
            finally:
                stopped.set()

        self.ctx.get_provider_by_id = Mock(return_value=NS(text_chat_stream=stream))
        e = self.ev("想去看海，怎么走？", mid="sea")
        await self.receive(e)
        e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001))

        async def join():
            return [v async for v in self.app.maybe_join(e)]

        drafting = asyncio.create_task(join())
        await asyncio.wait_for(blocked.wait(), 2)
        await self.app.read_room(self.ev("小绘先别说话", direct=True, sender="two"))
        self.assertEqual(await asyncio.wait_for(drafting, 2), [])
        self.assertTrue(stopped.is_set())
        self.ctx.get_provider_by_id.assert_called_once_with("draft")
        self.ctx.llm_generate.assert_not_called()
        self.assertEqual(len(self.app.social.rooms[e.unified_msg_origin].attempts), 1)
        group = store.handle("owner", {"action": "groups"})["groups"][0]["id"]
        row = store.handle("owner", {"action": "list", "group": group})["items"][0]
        item = store.handle("owner", {"action": "detail", "group": group, "id": row["id"]})["item"]
        self.assertEqual((item["kind"], item["stage"], item["reply"]), ("silent", "已撤销", ""))
        self.assertEqual(item["draft"], "先看下末班车")
        self.assertEqual(item["decision"]["起草状态"], "部分草稿")
        self.assertEqual(item["trace"]["requests"]["tokens"], 54)
        self.assertNotIn("private", str(item))
        self.assertNotIn("hidden", str(item))
        self.assertNotIn("先看下末班车", str(await self.app.get_observatory()))

    async def test_interrupt_cancels_blocked_non_streaming_provider(self):
        self.app.cfg["allow_independent_chime"] = True
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def generate(**kw):
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        self.ctx.llm_generate.side_effect = generate
        e = self.ev("这张风景图在哪里拍的")
        await self.receive(e)
        e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001))

        async def reply():
            return [v async for v in self.app.maybe_join(e)]

        task = asyncio.create_task(reply())
        await asyncio.wait_for(started.wait(), 2)
        await self.app.read_room(self.ev("小绘先别说话", direct=True))
        self.assertFalse(await asyncio.wait_for(task, 2))
        self.assertTrue(stopped.is_set())
        self.assertFalse(e.get_extra("_xh_review_draft"))
        self.assertFalse(self.app.social.pending)
        self.ctx.llm_generate.assert_awaited_once()

    async def test_unhurried_share_can_finish_over_an_aside(self):
        self.app.cfg["allow_independent_chime"] = True
        e = self.ev("快看今晚流星雨的延时摄影，比预报还密")
        await self.receive(e)
        decision = e.get_extra("_xh_decision")
        self.assertFalse(decision.busy)
        e.set_extra("_xh_decision", replace(decision, delay=0.001))

        async def stream(**kw):
            yield NS(is_chunk=True, completion_text="拍到")
            await self.app.read_room(self.ev("今晚的月亮我也拍了", sender="two"))
            yield NS(is_chunk=True, completion_text="了几颗呀？")
            yield NS(is_chunk=False, completion_text="拍到了几颗呀？", usage=NS(output=6))

        self.ctx.get_provider_by_id = Mock(return_value=NS(text_chat_stream=stream))
        self.assertEqual([v async for v in self.app.maybe_join(e)], ["拍到了几颗呀？"])
        self.assertEqual(e.get_extra("_xh_review_draft"), "拍到了几颗呀？")
        self.ctx.llm_generate.assert_not_called()
        self.assertFalse(self.app.social.pending)

    async def test_interrupt_after_final_text_during_review_prevents_post(self):
        async def unsupported(**kw):
            raise NotImplementedError
            yield

        self.ctx.get_provider_by_id = Mock(return_value=NS(text_chat_stream=unsupported))
        self.app.cfg["allow_independent_chime"] = True
        e = self.ev("这张风景图在哪里拍的")
        await self.receive(e)
        e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001))
        reviewed = []

        async def review(event, text):
            reviewed.append(text)
            if text:
                await self.app.read_room(self.ev("小绘，先别说话", direct=True))

        self.app.journal.optional = review
        self.assertFalse([v async for v in self.app.maybe_join(e)])
        self.ctx.llm_generate.assert_awaited_once()
        self.assertEqual(reviewed, [self.ctx.llm_generate.return_value.completion_text, ""])
        self.assertEqual(e.get_extra("_xh_review_draft"), reviewed[0])
        self.assertFalse(self.app.social.pending)

    async def test_planner_superseded_and_late_image(self):
        self.app.social.planner.mode = "llm"
        self.app.social.planner.provider = "tiny"
        self.app.cfg["allow_independent_chime"] = True
        photo = self.ev("", self.comp.Image(file="no"), mid="old")
        await self.app.read_room(photo)
        new = self.ev("我想知道这次什么时候开放")
        await self.receive(new)
        self.app.social.observe_image(photo, "照片：在楼顶搭了一个三脚架")
        self.assertIsNone(photo.get_extra("_xh_decision"))
        new.set_extra(
            "_xh_decision", replace(new.get_extra("_xh_decision"), delay=0.001)
        )

        async def inject(**kw):
            await self.app.read_room(self.ev("小绘先别说话", direct=True, sender="two"))
            return NS(completion_text="ask")

        self.ctx.llm_generate.side_effect = inject
        self.assertFalse([a async for a in self.app.maybe_join(new)])
        self.ctx.llm_generate.assert_awaited_once()
        self.assertEqual(
            self.ctx.llm_generate.await_args.kwargs["chat_provider_id"], "tiny"
        )

    async def test_busy_aside_and_sender_supplement(self):
        self.app.cfg["allow_independent_chime"] = True
        for i in range(5):
            await self.app.read_room(self.ev("哈哈哈", sender=str(i)))
        first = self.ev("快看今晚流星雨的延时摄影，比预报还密")
        await self.app.read_room(first)
        self.assertTrue(first.get_extra("_xh_decision").busy)
        second = self.ev("今晚居然有三颗一起划过去")
        await self.app.read_room(second)
        self.assertTrue(first.get_extra("_xh_gate").is_set())
        decision = second.get_extra("_xh_decision")
        self.assertGreater(decision.delay, 0)
        second.set_extra("_xh_decision", replace(decision, delay=0.001))

        async def during(**kw):
            await self.app.read_room(self.ev("今晚的月亮我也拍了", sender="two"))
            return NS(completion_text="要是能拍到同一颗，拿两边的时间一对就有意思了。")

        self.ctx.llm_generate.side_effect = during
        with patch("random.random", return_value=0):
            self.assertTrue([v async for v in self.app.maybe_join(second)])
        self.assertFalse(self.app.social.pending)

    async def test_wait_and_echo_do_not_send(self):
        self.app.cfg["allow_independent_chime"] = True
        e = self.ev("新赛季这个模式怎么拿到资格")
        await self.receive(e)
        e.set_extra("_xh_decision", replace(e.get_extra("_xh_decision"), delay=0.001))
        self.ctx.llm_generate.return_value = NS(completion_text=e.message_str + "呢？")
        self.assertFalse([v async for v in self.app.maybe_join(e)])
        counts = self.app.metrics.group(e.unified_msg_origin).counts
        self.assertEqual(counts["repeat"], 1)
        self.assertEqual(counts["posted"], 0)

    async def test_background_digest_records_supported_glossary_without_extra_calls(
        self,
    ):
        e = self.ev("测试")
        for _ in range(15):
            self.app.memory.record_message(
                e.unified_msg_origin, "one", "one", "天台局就是晚饭后组队观星"
            )
        self.ctx.llm_generate.return_value = NS(
            completion_text=json.dumps(
                {
                    "topic_digest": "约了晚上的观星活动",
                    "member_notes": [],
                    "glossary": [{"term": "天台局", "meaning": "晚饭后组队观星"}],
                },
                ensure_ascii=False,
            )
        )
        await self.app._run_background_digest(e, 15)
        self.ctx.llm_generate.assert_awaited_once()
        self.assertIn("天台局", self.app._glossary(e.unified_msg_origin, "来天台局吗"))
        req = await self.direct(self.ev("天台局还有空位吗", direct=True), "还有！")
        self.assertIn("不模仿", str(req.extra_user_content_parts))
        self.assertNotIn("晚饭后组队观星", guidance(req))

    async def test_short_retry_and_missing_provider(self):
        e = self.ev("你说呢", direct=True)
        await self.direct(e, "要不试试这个？")
        query = self.ev("然后呢", mid="2")
        await self.receive(query)
        gen = self.app.maybe_join(query)
        self.assertEqual((await anext(gen)).prompt, "然后呢")
        repeated = self.ev("然后呢？", direct=True, mid="3")
        await self.receive(repeated)
        self.assertTrue(repeated.block)
        await gen.aclose()
        self.assertFalse(self.app.social.inflight)
        await self.direct(self.ev("今晚呢", direct=True), "嗯？")
        self.ctx.get_current_chat_provider_id.side_effect = LookupError("unavailable")
        query = self.ev("然后呢", mid="4")
        await self.receive(query)
        self.assertFalse([v async for v in self.app.maybe_join(query)])
        self.ctx.llm_generate.assert_not_awaited()

    async def test_no_paid_work_when_session_disallows_or_memory_off(self):
        e = self.ev("测试")
        self.restrictions.return_value = {"provider_settings.enable": False}
        await self.app._run_background_digest(e, 40)
        self.ctx.llm_generate.assert_not_called()
        self.app.cfg["enable_group_memory"] = False
        self.assertIn("未开启", await self.app.recall_group_memory(e, "测试"))
        self.assertIn("未开启", (await anext(self.app.cmd_digest(e))))
        out = await anext(self.app.cmd_status(e))
        self.assertIn(f"卡丘设定 {self.app.lore_db.chunk_count:,} 条", out)
        self.assertIn("群记忆：关", out)
        metadata = (Path(self.folder.name) / PLUGIN_ID / "metadata.yaml").read_text(
            "utf8"
        )
        self.assertIn(re.search(r"^version:\s+(\S+)", metadata, re.M)[1], out)
        # Review is off here: no route may serve chat records or group memory.
        self.assertEqual(
            [call.args[0] for call in self.ctx.register_web_api.call_args_list],
            [f"/{PLUGIN_ID}/{name}" for name in ("observatory", "panel", "lore")],
        )

    async def test_status_and_observatory_list_search_sources(self):
        e = self.ev("测试")
        async def status(detail=""):
            return await anext(self.app.cmd_status(e, detail))

        self.assertIn("联网预查已开，没有可用来源", await status())
        self.ctx.get_config = lambda umo=None: self.botcfg
        tools = {
            "web_search_bing": NS(active=True),
            "anysearch_search": NS(active=True),
            "web_search_custom": NS(active=True),
        }
        self.ctx.get_llm_tool_manager = lambda: NS(get_func=tools.get)
        settings = self.botcfg["provider_settings"]
        settings.update(web_search=False, websearch_provider="baidu_ai_search")
        self.assertIn("弦序列稳定", await status())
        self.assertIn("1. 必应\n2. AnySearch\n", await status("详细"))
        settings["web_search"] = True
        self.app.search_resting["web_search_baidu"] = (time.monotonic() + 60, "quota")
        self.assertIn("百度额度用完，已换必应", await status())
        self.assertIn("1. 百度：额度用完，停 1 分钟\n2. 必应", await status("详细"))
        self.app.cfg["search_sources"] = ["web_search_custom", "web_search_bing"]
        shown = self.app.metrics.snapshot(self.app)["settings"]
        self.assertEqual(shown["search_sources"], ["web_search_custom", "必应"])
        self.assertTrue(shown["search_available"])
        self.app.cfg["enable_anysearch"] = False
        self.assertIn("【联网预查】关", await status("详细"))
        self.assertNotIn("【联网预查】", await status())

    async def ask(self, text, *other, sender="one", contexts=(), room=""):
        e = self.ev(text, *other, direct=True, sender=sender)
        req = e.request_llm(prompt=text, conversation=NS(cid="dialogue"))
        req.system_prompt = "人格"
        req.contexts = list(contexts)
        if room:
            req.extra_user_content_parts = [{"type": "text", "text": room}]
        await self.app.on_llm_request(e, req)
        return e, req

    async def test_system_prompt_never_changes_between_turns(self):
        turns = {}
        for text, other in (
            ("哈哈哈笑死", ()),
            ("星绘的主动技能觉醒三是什么效果", ()),
            ("请问 nginx 反代报错 502 怎么排查", ()),
            ("图里那个角色是谁", ()),
            ("这个对吗", (self.comp.Image(file="no"),)),
        ):
            e, req = await self.ask(text, *other)
            turns[e.get_extra("_xiaohui_turn_mode")] = guidance(req)
            self.assertTrue(all(p["_no_save"] for p in req.extra_user_content_parts))
            self.assertEqual(req.prompt, text)
            turns.setdefault("system", set()).add(req.system_prompt)
        self.assertEqual(set(turns), {"casual", "lore", "assistant", "system"})
        (system,) = turns["system"]
        self.assertTrue(system.startswith("人格\n\n"))
        self.assertIn("临时护甲等量的护甲值", turns["lore"])
        self.app.cfg["enable_auto_router"] = False
        _, req = await self.ask("图里那个角色是谁", sender="two")
        self.assertEqual(req.system_prompt, system)
        self.assertIn("没有明确关联的图片", guidance(req))

    async def test_lookup_tool_adds_only_new_passages_and_stops(self):
        e, req = await self.ask("星绘主动技能觉醒三怎么点")
        seen = guidance(req)
        self.assertLess(len(seen), 2000 + 700)
        for query in ("星绘 主动技能 觉醒", "星绘 大招 数值", "星绘 战术技能 数值"):
            text = await self.app.search_strinova_wiki(e, query)
            self.assertLessEqual(len(text), 2200 + 10)
            for passage in text.split("\n\n"):
                self.assertNotIn(passage, seen)
            seen += text
        self.assertIn("星空之门", seen)
        self.assertIn(
            "不要再次回想", await self.app.search_strinova_wiki(e, "星绘 剧情")
        )
        other, _ = await self.ask("早呀")
        first = await self.app.search_strinova_wiki(other, "崩溃症")
        self.assertIn("星绘的个人诊疗笔记", first)
        self.assertIn(
            "上文都有了", await self.app.search_strinova_wiki(other, "崩溃症")
        )
        self.assertIn("暂无", await self.app.search_strinova_wiki(other, "qwxv"))

    async def test_old_tool_results_stay_whole_only_for_a_direct_followup(self):
        call = {
            "id": "c1",
            "type": "function",
            "function": {"name": "t", "arguments": "{}"},
        }
        history = [
            {"role": "user", "content": "查一下"},
            {"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "c1", "content": "详情" * 900},
            {"role": "assistant", "content": "查到了。"},
        ]
        _, req = await self.ask("早", contexts=history, sender="one")
        self.assertIn("原长 1800 字", req.contexts[2]["content"])
        _, req = await self.ask("那第二条呢", contexts=history, sender="one")
        self.assertEqual(req.contexts, history)
        _, req = await self.ask("晚上吃什么", contexts=history, sender="two")
        self.assertEqual(req.contexts[2]["tool_call_id"], "c1")
        self.assertLess(len(req.contexts[2]["content"]), 240)

    async def test_banter_sees_less_of_the_room_than_a_recap(self):
        lines = "\n".join(f"[u{i % 9}/10:00:{i:02d}]: 第{i}条消息" for i in range(40))
        room = (
            "<system_reminder>You are in a group chat. Belows are group chat context after "
            f"your last reply:\n--- BEGIN CONTEXT---\n{lines}\n--- END CONTEXT ---\n</system_reminder>"
        )
        _, req = await self.ask("哈哈哈笑死", room=room)
        light = req.extra_user_content_parts[0]["text"]
        self.assertIn("（最新 15 条）", light)
        _, req = await self.ask("你们刚才在聊啥", room=room)
        full = req.extra_user_content_parts[0]["text"]
        self.assertIn("（最新 25 条）", full)
        self.assertIn("第39条消息", light)
        self.assertLess(len(light), len(full))
