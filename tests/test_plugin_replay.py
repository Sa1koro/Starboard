"""Replay the installed ZIP through AstrBot's group handlers, without network I/O."""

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

    def __init__(self, comp, text, *other, mid="msg", direct=False, sender="one"):
        self.chain = [comp.Plain(text=text), *other]
        self.message_str = text
        self.message_obj = NS(message_id=mid)
        self.is_at_or_wake_command = direct
        self.sender = sender
        self.extra = {}

    def get_group_id(self):
        return "room"

    def get_platform_name(self):
        return "demo"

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
        return False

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
    EventMessageType = NS(GROUP_MESSAGE=1)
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
        for k in ("Plain", "At", "AtAll", "Face", "Json", "Node", "Nodes", "Image", "Reply"):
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
            get_all_providers=Mock(return_value=["chat"]),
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

    def qq(self, text, *parts, **kwargs):
        event = self.ev(text, self.comp.At(qq="bot"), *parts, direct=True, **kwargs)
        event.get_platform_name = lambda: "aiocqhttp"
        event.send = AsyncMock()
        return event

    async def test_qq_two_people_questioning_one_reply_get_one_answer(self):
        await self.app.terminate()
        self.cfg.update(enable_review=True, review_groups=["room"], reviewers=["owner"],
                        question_wait_seconds=1)
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        quote = self.comp.Reply(
            id="reply", sender_id="bot", message_str="我把图纸和厂房说到一起了。",
            chain=[self.comp.Reply(id="before"), self.comp.Plain(text="我把图纸和厂房说到一起了。")],
        )
        first = self.qq("台积电是美国厂房吗？", quote, sender="one", mid="a")
        first.role = "admin"
        second = self.qq("细说图纸在哪个美国厂房", quote, sender="two", mid="b")
        other = self.qq("晚饭吃什么", sender="three", mid="c")
        self.app.mode_overrides[first.unified_msg_origin] = "assistant"
        for event in (first, second, other):
            await self.receive(event)

        async def start(e):
            self.assertEqual([s async for s in self.app.maybe_join(e)], [])
            if e.block:
                return None
            req = e.request_llm(prompt=e.message_str, conversation=NS(cid="dialogue"))
            await self.app.on_llm_request(e, req)
            return req

        one, two, three = await asyncio.gather(start(first), start(second), start(other))
        self.assertIsNone(one)
        self.assertIn("群友1（one）：" + first.message_str, str(two.extra_user_content_parts))
        self.assertIn("群友2（two）：" + second.message_str, str(two.extra_user_content_parts))
        self.assertIn("共同的点只讲一遍", guidance(two))
        self.assertNotIn("同题提问", str(three.extra_user_content_parts))
        self.assertFalse(self.app.questions.pending)

        answer = "我把两件事混在一起了。\n" + "厂房的位置和图纸的设计地点是两个问题。" * 11
        second.result = NS(chain=[self.comp.Plain(text=answer)], is_llm_result=lambda: True)
        await self.app.on_decorating_result(second)
        self.assertEqual(len(second.result.chain), 1)
        node = second.result.chain[0]
        self.assertIsInstance(node, self.comp.Node)
        self.assertEqual((node.uin, node.name, node.content[0].text), ("bot", "小绘精灵", answer))
        await self.app.remember_speech(second)
        self.assertEqual(self.app.metrics.group(first.unified_msg_origin).counts["direct"], 1)
        window, = self.app.social.windows[first.unified_msg_origin]
        for event in (first, second):
            self.assertTrue(window.includes(event.sender))
            self.assertIn("当前群友问：" + event.message_str, window.context(event.sender))
            follow = self.ev("细说", sender=event.sender, mid="next" + event.sender)
            await self.receive(follow)
            self.assertIs(follow.get_extra("_xh_previous"), window)
        self.assertFalse(window.includes("three"))
        self.assertEqual(window.reply, answer[:320])
        store = self.app.journal.store
        room = store.handle("owner", {"action": "groups"})["groups"][0]["id"]
        def review(action, **kw):
            return store.handle("owner", dict(action=action, group=room, **kw))
        rows = {r["text"]: r for r in review("list")["items"]}
        parent, child = rows[second.message_str], rows[first.message_str]
        self.assertEqual(child["stage"], "已合并")
        self.assertFalse(child["reply"])
        self.assertEqual(review("detail", id=child["id"])["item"]["merged"]["reply"], answer)
        decision = review("detail", id=parent["id"])["item"]["decision"]
        self.assertEqual((decision["同题提问"], decision["回复方式"]), (2, "合并转发"))
        review("delete", id=parent["id"], revision=parent["revision"])
        self.assertNotIn("merged", review("detail", id=child["id"])["item"])

    async def test_question_windows_match_topic_without_absorbing_commands_or_other_rooms(self):
        questions = importlib.import_module(f"{PLUGIN_ID}.xiaohui.questions")
        read = questions.Question.read
        ask = self.qq("FP8 推理会不会更慢？")
        similar = self.qq("FP8 速度如何？", sender="two")
        self.assertTrue(read(ask).related(read(similar)))
        self.assertFalse(read(ask).related(read(self.qq("怎么弄 nginx 代理？"))))
        self.assertFalse(read(self.qq("你怎么看苹果")).related(read(self.qq("你怎么看三星"))))
        def quoting(mid, text):
            return read(self.qq(text, self.comp.Reply(id=mid, sender_id="bot")))
        self.assertFalse(quoting(1, "推理速度").related(quoting(2, "推理速度")))
        self.assertFalse(quoting(1, "FP8 模型").related(quoting(1, "去吃晚饭？")))
        for e in (self.qq("/reset"), self.qq("那我呢"), self.qq("看看", self.comp.Image()),
                  self.qq("问你", self.comp.At(qq="other")),
                  self.qq("问你", self.comp.Reply(id="x", sender_id="one"))):
            self.assertIsNone(read(e))
        similar.unified_msg_origin = "demo:GroupMessage:elsewhere"
        pool = self.app.questions
        await asyncio.gather(pool.collect(ask, 0.01), pool.collect(similar, 0.01))
        self.assertIsNone(ask.get_extra("_xh_question_batch"))
        self.assertFalse(similar.block)
        self.app.cfg["question_wait_seconds"] = 0
        await self.receive(ask)
        self.assertFalse([r async for r in self.app.maybe_join(ask)])
        self.assertFalse(pool.pending)

    async def test_qq_missed_request_and_shutdown_release_the_other_questions(self):
        pool = self.app.questions
        questions = importlib.import_module(f"{PLUGIN_ID}.xiaohui.questions")
        one, two = self.qq("这个 FP8 怎么跑？"), self.qq("FP8 慢吗？", sender="two")
        with patch.object(questions, "_ACCEPT_TIMEOUT", 0.02):
            await asyncio.gather(pool.collect(one, 0.01), pool.collect(two, 0.01))
        self.assertFalse(two.block)
        late = one.request_llm(prompt=one.message_str)
        self.assertFalse(one.get_extra("_xh_question_batch").accept(late, None))
        self.assertFalse(late.extra_user_content_parts)
        waiting = asyncio.create_task(pool.collect(two, 3))
        await asyncio.sleep(0)
        self.assertTrue(pool.pending)
        pool.close()
        await asyncio.wait_for(waiting, 1)
        self.assertFalse(pool.pending)
        self.assertFalse(two.block)

    async def test_qq_bubbles_only_send_tail_after_first_and_remember_once(self):
        first = "这几天一直在等那场流星雨，连观星的毯子都从柜子里翻出来了。"
        second = "前辈要是也睡不着，就来屋顶陪我看一会吧，我把视野最好的那个位置留给你。"
        for failed in (False, True):
            e = self.qq("晚上去做什么？", mid=str(failed))
            await self.receive(e)
            e.set_extra("_xh_dialog_cid", "dialogue")
            e.set_extra("_xiaohui_turn_mode", "casual")
            e.result = NS(chain=[self.comp.Plain(text=first + second)], is_llm_result=lambda: True)
            await self.app.on_decorating_result(e)
            self.assertEqual(e.result.chain[0].text, first)
            e.send.assert_not_awaited()
            e.result.chain.insert(0, self.comp.Reply(id=e.message_obj.message_id))
            if failed:
                e.send.side_effect = OSError("adapter failed")
            with patch("asyncio.sleep", new_callable=AsyncMock):
                await self.app.remember_speech(e)
                await self.app.remember_speech(e)
            e.send.assert_awaited_once_with(second)
            window = self.app.social.windows[e.unified_msg_origin][-1]
            self.assertEqual(window.reply, first if failed else first + "\n" + second)

    async def test_qq_readable_markdown_and_native_segmentation(self):
        e = self.qq("看一下")
        e.set_extra("_xiaohui_turn_mode", "assistant")
        def result(text):
            return NS(chain=[self.comp.Plain(text=text)], is_llm_result=lambda: True)
        e.result = result("**上游**用到 `EDA`，见[资料](https://example.org)。")
        await self.app.on_decorating_result(e)
        self.assertEqual(e.result.chain[0].text, "上游用到 EDA，见资料（https://example.org）。")
        for block in ("## 例子\n```python\n    a = 2 ** 3\n```", "|名称|价格|\n|---|---|\n|甲|20|"):
            e = self.qq("看一下")
            e.set_extra("_xiaohui_turn_mode", "assistant")
            e.result = result(block)
            await self.app.on_decorating_result(e)
            body = e.result.chain[0].content[0].text
            self.assertIn("    a = 2 ** 3" if "python" in block else "甲　20", body)
            self.assertNotIn("```", body)
            self.assertNotIn("---", body)
        self.botcfg["platform_settings"] = {"segmented_reply": {"enable": True}}
        e = self.qq("今晚呢？")
        e.set_extra("_xiaohui_turn_mode", "casual")
        e.result = result("今晚要是有空的话，就一起去看流星吧。" * 5)
        await self.app.on_decorating_result(e)
        self.assertFalse(e.get_extra("_xh_qq_tail"))
        self.assertEqual(len(e.result.chain[0].text), 5 * len("今晚要是有空的话，就一起去看流星吧。"))

    async def test_qq_layout_respects_boundaries_and_never_rewrites_media(self):
        text = "天气预报说今晚可以去看星星。" * 6
        layout = importlib.import_module(f"{PLUGIN_ID}.xiaohui.qq_reply")
        self.assertIsNone(layout.two_parts("“" + text + "”"))
        self.assertIsNone(layout.two_parts("明天见。"))
        self.assertIsNone(layout.two_parts("安" * 90))
        for mode, size, forward in (("assistant", 179, False), ("assistant", 180, True),
                                    ("lore", 180, True), ("casual", 299, False), ("casual", 300, True)):
            e = self.qq("还有呢？")
            e.set_extra("_xiaohui_turn_mode", mode)
            e.result = NS(chain=[self.comp.Plain(text="字" * size)], is_llm_result=lambda: True)
            await self.app.on_decorating_result(e)
            self.assertEqual(isinstance(e.result.chain[0], self.comp.Node), forward)
        e = self.qq("看图")
        e.set_extra("_xiaohui_turn_mode", "assistant")
        chain = [self.comp.Plain(text=text * 4), self.comp.Image(file="x")]
        e.result = NS(chain=chain, is_llm_result=lambda: True)
        await self.app.on_decorating_result(e)
        self.assertIs(e.result.chain, chain)
        self.app.cfg["qq_reply_layout"] = False
        e.result.chain = chain[:1]
        await self.app.on_decorating_result(e)
        self.assertIsInstance(e.result.chain[0], self.comp.Plain)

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

    async def _qwen_group_turn(self):
        await self.app.terminate()
        self.cfg.update(
            enable_review=True, review_groups=["room"], reviewers=["owner"],
            question_wait_seconds=0, non_streaming_provider_id="",
        )
        self.ctx.get_current_chat_provider_id.return_value = "local/Qwen4-35B"
        self.botcfg["provider_settings"]["streaming_response"] = True
        self.botcfg["agent"] = {"runtime": "astrbot", "config": {"model": {"fallback_provider_ids": []}}}
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)

        event = self.qq("晚饭想吃什么", mid="dinner")
        await self.receive(event)
        self.assertIs(event.get_extra("enable_streaming"), False)
        self.assertIs(event.get_extra("enable_reasoning"), False)
        self.assertFalse([reply async for reply in self.app.maybe_join(event)])
        req = event.request_llm(prompt=event.message_str, conversation=NS(cid="dialogue"))
        req.system_prompt = "<safety_instructions>安全提示</safety_instructions>\n角色"
        req.contexts = [
            {"role": "user", "content": "历史问题"},
            {"role": "assistant", "content": [
                {"type": "think", "think": "private", "encrypted": "opaque"},
                {"type": "text", "text": "old-hidden</think>历史回答"},
            ]},
        ]
        req.extra_user_content_parts = [
            {"type": "text", "text": "<Quoted Message>晚饭</Quoted Message>"},
            {"type": "text", "text": (
                "<system_reminder>You are in a group chat.\n--- BEGIN CONTEXT---\n"
                "[a/10:00:01]: 之前的群消息\n--- END CONTEXT ---\n</system_reminder>"
            )},
        ]
        await self.app.on_llm_request(event, req)
        return event, req

    @staticmethod
    def _blocked_qwen_turn(req):
        # The native runner has already assembled the current input and skipped on_llm_response.
        error = "PermissionDeniedError: Error code: 403 - {'error': {'code': 'blocked_input'}}"
        messages = [
            {"role": "system", "content": req.system_prompt}, *req.contexts,
            {"role": "user", "content": [{"type": "text", "text": req.prompt}, *req.extra_user_content_parts]},
        ]
        runner = NS(messages=messages, run_error=error, run_end_reason="error")
        return runner, NS(role="err", completion_text=error)

    def _review_item(self, event):
        store = self.app.journal.store
        room = store.handle("owner", {"action": "groups"})["groups"][0]["id"]
        return store.handle("owner", {
            "action": "detail", "group": room, "id": self.app.journal.record_id(event),
        })["item"]

    async def test_qwen_main_reply_cleans_history_split_parts_and_review_before_delivery(self):
        event, req = await self._qwen_group_turn()
        self.assertEqual(req.contexts[-1]["content"], [{"type": "text", "text": "历史回答"}])
        event.set_extra("_llm_reasoning_content", "private")
        parts = [self.comp.Plain(text=text) for text in ("hidden</thi", "nk>想吃豆花。")]
        response = NS(
            role="assistant", completion_text="hidden</think>想吃豆花。", result_chain=NS(chain=parts),
            reasoning_content="private", reasoning_signature="opaque",
        )
        await self.app.on_llm_response(event, response)
        self.assertIsNone(event.get_extra("_llm_reasoning_content"))
        self.assertIsNone(response.reasoning_content)
        self.assertIsNone(response.reasoning_signature)
        self.assertEqual(response.completion_text, "想吃豆花。")
        self.assertEqual("".join(part.text for part in parts), response.completion_text)
        event.result = NS(chain=parts, is_llm_result=lambda: True)
        await self.app.on_decorating_result(event)
        await self.app.remember_speech(event)
        item = self._review_item(event)
        self.assertEqual((item["draft"], item["reply"]), ("想吃豆花。", "想吃豆花。"))
        self.assertIn("历史推理", item["decision"]["精简上下文"])
        for private in ("hidden", "opaque", "private"):
            self.assertNotIn(private, str(item))
        self.ctx.llm_generate.assert_not_awaited()

    async def test_qwen_blocked_input_recovers_once_in_history_and_journal(self):
        event, req = await self._qwen_group_turn()
        runner, response = self._blocked_qwen_turn(req)
        self.assertIn("之前的群消息", str(runner.messages[-1]))
        self.ctx.llm_generate.return_value = NS(
            role="assistant", completion_text="hidden</think>（轻轻眨了眨眼）想吃豆花。",
            raw_completion={"model": "Qwen4-35B"}, usage=NS(input_cached=90, input_other=20, output=7),
        )
        await self.app.finish_qwen_turn(event, runner, response)
        await self.app.finish_qwen_turn(event, runner, response)
        self.ctx.llm_generate.assert_awaited_once()
        retry = self.ctx.llm_generate.await_args.kwargs
        self.assertEqual(retry["chat_provider_id"], "local/Qwen4-35B")
        system, user = retry["contexts"]
        self.assertEqual(system["content"], req.system_prompt)
        self.assertIn("安全提示", system["content"])
        self.assertEqual(user["content"][0]["text"], event.message_str)
        self.assertIn("<Quoted Message>晚饭", str(user))
        self.assertIn("<turn_guidance>", str(user))
        self.assertNotIn("之前的群消息", str(user))
        self.assertEqual((runner.run_end_reason, runner.run_error), ("completed", None))
        self.assertEqual(response.role, "assistant")
        self.assertEqual(response.completion_text, "想吃豆花。")
        self.assertEqual(runner.messages[-1], {"role": "assistant", "content": response.completion_text})
        event.send.assert_not_awaited()
        event.result = NS(chain=[self.comp.Plain(text=response.completion_text)], is_llm_result=lambda: True)
        await self.app.on_decorating_result(event)
        await self.app.remember_speech(event)
        item = self._review_item(event)
        self.assertEqual((item["stage"], item["reply"], item["model"]), ("已发送", "想吃豆花。", "Qwen4-35B"))
        self.assertEqual(item["trace"]["requests"]["tokens"], 117)
        self.assertEqual(item["decision"]["请求结果"], "恢复成功")
        self.assertNotIn("hidden", str(item))
        self.assertNotIn("blocked_input", str(item))
        group = self.app.metrics.group(event.unified_msg_origin)
        self.assertEqual(group.faults["对话 · 输入拦截"], 1)
        self.assertEqual(group.faults["对话 · 恢复成功"], 1)
        self.assertEqual(group.costs["对话"], 117)

    async def test_qwen_active_host_fallback_prevents_an_extra_request(self):
        event, req = await self._qwen_group_turn()
        self.botcfg["agent"]["config"]["model"]["fallback_provider_ids"] = ["other"]
        runner, response = self._blocked_qwen_turn(req)
        await self.app.finish_qwen_turn(event, runner, response)
        self.ctx.llm_generate.assert_not_awaited()
        self.assertEqual(response.role, "err")
        self.assertEqual(runner.messages[-1]["role"], "user")
        self.assertNotIn("blocked_input", response.completion_text)
        event.result = NS(chain=[self.comp.Plain(text=response.completion_text)], is_llm_result=lambda: True)
        await self.app.remember_speech(event)
        item = self._review_item(event)
        self.assertEqual((item["stage"], item["reason"]), ("请求未完成", "输入拦截"))
        self.assertFalse(item["reply"])
        self.assertFalse(self.app.social.windows.get(event.unified_msg_origin))
        self.assertNotIn("blocked_input", str(item))

    async def test_qwen_session_revoked_after_request_suppresses_recovery(self):
        event, req = await self._qwen_group_turn()
        runner, response = self._blocked_qwen_turn(req)
        self.restrictions.return_value = {"provider_settings.enable": False}
        await self.app.finish_qwen_turn(event, runner, response)
        self.restrictions.assert_awaited_with(event.unified_msg_origin)
        self.ctx.llm_generate.assert_not_awaited()
        event.send.assert_not_awaited()
        self.assertEqual((response.role, runner.run_end_reason), ("err", "error"))
        self.assertEqual(self._review_item(event)["stage"], "已请求")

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

    def _digest_state(self, umo):
        with self.app.memory._connect() as db:
            return self.app.digests.status(db, umo)

    async def test_digest_drains_two_batches_and_isolates_only_rejected_rows(self):
        event = self.ev("整理")
        umo = event.unified_msg_origin
        self.app.cfg.update(summary_provider_id="local/Qwen4", memory_exclude_terms=["无需保留"])
        for i in range(31):
            line = {2: "无需保留这句话", 5: "第一种测试拒绝", 25: "第二种测试拒绝"}.get(i, f"今晚看星星{i}")
            self.app.memory.record_message(umo, "99990000", "同名", line)

        async def generate(**kw):
            self.assertEqual(kw["chat_provider_id"], "local/Qwen4")
            self.assertEqual(kw["contexts"], [])
            self.assertNotIn("99990000", kw["prompt"])
            self.assertNotIn("无需保留", kw["prompt"])
            if "第一种测试拒绝" in kw["prompt"]:
                exc = RuntimeError("Forbidden")
                exc.status_code = 403
                exc.body = {"error": {"code": "blocked_input"}}
                raise exc
            if "第二种测试拒绝" in kw["prompt"]:
                raise RuntimeError("Error code: 451 - blocked_output")
            return NS(completion_text='hidden</think>' + '{"topic_digest":"观星"}', usage=NS(output=7))

        self.ctx.llm_generate.side_effect = generate
        await self.app._run_background_digest(event, 15)
        queue = self.app.digests
        self.assertNotIn(umo, queue.timers)
        info = self._digest_state(umo)
        self.assertEqual((info["pending"], info["held"], info["failures"]), (0, 3, 0))
        with self.app.memory._connect() as db:
            self.assertEqual(db.execute("SELECT SUM(msg_count) FROM group_digests").fetchone()[0], 28)
            held = db.execute("SELECT hold_reason FROM group_messages WHERE summarized=2 ORDER BY id").fetchall()
            self.assertEqual([r[0] for r in held], ["群记忆排除词", "输入拦截", "输出拦截"])
        self.assertGreater(self.app.metrics.group(umo).costs["摘要"], 0)
        self.assertFalse(self.app.memory.search_history(umo, "测试拒绝"))
        self.assertNotIn("测试拒绝", self.app.memory.get_recent_raw_lines(umo, 50))
        self.assertNotIn("hidden", str(self.app.memory.get_recent_digests(umo)))

    async def test_digest_transient_failures_keep_pending_rows_and_resume_after_reload(self):
        event = self.ev("整理")
        umo = event.unified_msg_origin
        for i in range(15):
            self.app.memory.record_message(umo, "one", "名字", f"观星{i}")
        quota = RuntimeError("quoted request contains the text blocked_input")
        quota.status_code = 429
        self.ctx.llm_generate.side_effect = [quota, RuntimeError("Error code: 403 - access denied"),
                                             TimeoutError(), NS(completion_text="not json"), NS(completion_text="")]
        for i, expected in enumerate(("被限流", "服务拒绝访问", "超时", "格式错误", "空回复"), 1):
            queue = self.app.digests
            self.assertTrue(queue.start(event, manual=True))
            self.assertFalse(queue.start(event, manual=True))
            await queue.tasks[umo]
            info = self._digest_state(umo)
            self.assertEqual(info["last_error"], expected)
            self.assertEqual((info["pending"], info["held"], info["failures"]), (15, 0, i))
            self.assertGreater(info["retry_at"], info["error_at"])
            self.assertIn(umo, queue.timers)
            self.assertEqual(self.ctx.llm_generate.await_count, i)
        await self.app.terminate()
        self.assertFalse(queue.timers)
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        self.assertEqual(self.app._digest_failures[umo], 5)
        self.ctx.llm_generate.side_effect = None
        self.ctx.llm_generate.return_value = NS(completion_text='{"topic_digest":"恢复整理"}')
        queue = self.app.digests
        queue.observed(event, 15)
        await queue.tasks[umo]
        self.assertEqual(self.ctx.llm_generate.await_count, 5)
        self.assertTrue(queue.start(event, manual=True))
        await queue.tasks[umo]
        info = self._digest_state(umo)
        self.assertEqual((info["failures"], info["pending"], info["retry_at"]), (0, 0, 0))
        self.assertTrue(info["last_success"])

    async def test_digest_upgrade_recovers_a_quiet_room_only_once(self):
        event, _ = await self._qwen_group_turn()
        umo = event.unified_msg_origin
        with self.app.memory._connect() as db:
            db.execute("UPDATE group_messages SET authored=NULL")
        await self.app.terminate()
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        self.ctx.llm_generate.return_value = NS(completion_text='{"topic_digest":"晚饭"}')
        await self.app.initialize()
        await self.app.digests.tasks[umo]
        self.app.memory.record_message(umo, "two", "另一位", "新消息")
        await self.app.resume_digests()
        data = await self.app.panel.boot("api_key:monitor")
        room, = data["rooms"]
        self.assertEqual((room["room"], room["name"], room["records"]), ("", "", 0))
        self.assertNotIn(event.message_str, str(data))
        self.assertNotIn(umo, str(data))
        info = room["digest"]
        self.assertEqual((info["startup_pending"], info["startup_remaining"], info["pending"]), (1, 0, 1))
        self.assertTrue(info["last_success"])
        await self.app.terminate()
        self.app = type(self.app)(self.ctx, self.cfg)
        self.addAsyncCleanup(self.app.terminate)
        await self.app.initialize()
        self.assertFalse(self.app.digests.tasks)
        self.ctx.llm_generate.assert_awaited_once()

    async def test_digest_cold_start_checks_permissions_and_keeps_retry_deadline(self):
        event, _ = await self._qwen_group_turn()
        umo = event.unified_msg_origin
        with self.app.memory._connect() as db:
            db.execute("INSERT INTO digest_jobs(umo,target,retry_at,failures) VALUES(?,1,?,1)",
                       (umo, time.time() + 600))
        self.ctx.get_all_providers.return_value = []
        await self.app.initialize()
        self.assertFalse(self.app.digests.startup)
        self.restrictions.return_value = {"provider_settings.enable": False}
        await self.app.resume_digests()
        self.assertFalse(self.app.digests.startup)
        self.restrictions.return_value = {}
        self.app.journal.store.allowed.clear()
        await self.app.resume_digests()
        self.assertFalse(self.app.digests.startup)
        self.app.journal.store.allowed.add("room")
        await self.app.resume_digests()
        await self.app.digests.tasks[umo]
        self.assertIn(umo, self.app.digests.timers)
        self.ctx.llm_generate.assert_not_awaited()

    async def test_digest_manual_partial_authorized_and_exact_snapshot(self):
        event, _ = await self._qwen_group_turn()
        umo = event.unified_msg_origin
        store = self.app.journal.store
        panel = importlib.import_module(f"{PLUGIN_ID}.xiaohui.panel").Panel(self.app)
        group = store.handle("owner", {"action": "groups"})["groups"][0]["id"]
        body = {"action": "summarize", "group": group}
        for user in ("guest", "api_key:user"):
            self.assertFalse((await panel.panel(user, body))["ok"])
        self.restrictions.return_value = {"provider_settings.enable": False}
        self.assertFalse((await panel.panel("owner", body))["ok"])
        self.restrictions.return_value = {}

        async def append_later(**kwargs):
            self.app.memory.record_message(umo, "later", "另一位", "这是后来发的")
            return NS(completion_text='{"topic_digest":"晚饭"}')

        self.ctx.llm_generate.side_effect = append_later
        self.assertTrue((await panel.panel("owner", body))["started"])
        await self.app.digests.tasks[umo]
        self.ctx.llm_generate.assert_awaited_once()
        self.assertEqual(self._digest_state(umo)["pending"], 1)
        self.assertEqual(self.app.memory.fetch_unsummarized_batch(umo)[0]["sender_id"], "later")
        summary = await panel.boot("owner")
        self.assertEqual(summary["rooms"][0]["digest"]["pending"], 1)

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

    async def test_bundled_player_terms_are_local_and_independent_of_group_learning(self):
        self.app.cfg.update(enable_group_memory=False, learn_glossary=False)
        event, req = await self.ask("唐猫是谁？")
        self.assertEqual(event.get_extra("_xiaohui_turn_mode"), "lore")
        self.assertEqual(event.get_extra("_xh_evidence"), "local")
        self.assertIn("米雪儿·李", guidance(req))
        self.assertIn("社区说法", guidance(req))
        self.assertNotIn("【玩家用语", await self.app.search_strinova_wiki(event, "唐猫"))
        self.assertIn("喵喵卫士", self.app.social.glossary("room", "唐猫又在滋人了"))
        self.assertEqual(self.app.social.glossary("room", "哈基米额度没了"), "")
        self.app.cfg["enable_lore_pre_inject"] = False
        self.assertEqual(self.app.social.glossary("room", "唐猫又在滋人了"), "")
        other, req = await self.ask("唐猫是谁？")
        self.assertNotIn("【玩家用语", guidance(req))
        self.assertIn("【玩家用语", await self.app.search_strinova_wiki(other, "糖猫"))

    async def test_immediate_player_question_continues_through_group_cooldown(self):
        self.app.social.planner.mode = "local"
        await self.direct(self.ev("唐猫是谁？", direct=True), "玩家在说米雪儿呀。")
        follow = self.ev("那哈基米呢？", mid="next")
        await self.receive(follow)
        self.assertEqual(follow.get_extra("_xh_decision").action, "followup")
        (req,) = [r async for r in self.app.maybe_join(follow)]
        await self.app.on_llm_request(follow, req)
        self.assertIn("米雪儿·李", guidance(req))
        self.assertEqual(follow.get_extra("_xh_evidence"), "local")
        self.ctx.llm_generate.assert_not_called()
        await self.direct(self.ev("糖猫呢？", direct=True, mid="again"), "也是米雪儿。")
        tech = self.ev("那哈基米额度呢？", mid="tech")
        await self.receive(tech)
        self.assertIsNone(tech.get_extra("_xh_previous"))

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
