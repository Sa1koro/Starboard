import asyncio
import importlib
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

from xiaohui.memory import compact_image_blocks
from xiaohui.pictures import RecentPictures, group_caption
from xiaohui.social import Room, accept_chime


class RoomTests(unittest.TestCase):
    def test_exact_wake_and_false_positives(self):
        for text in (
            "小绘呢",
            "怎么好久不见小绘精灵说话了",
            "好久没见小绘了",
            "我想小绘了",
            "小绘今天怎么没声了",
            "小绘在不在？",
        ):
            self.assertEqual(Room().observe(text, "a", 0).action, "summon", text)
        for text in (
            "他说“小绘呢”",
            "别喊小绘呢",
            "小绘呢这个命令怎么用",
            "她在问小绘呢",
            "我不想小绘了",
            "小绘的技能怎么样",
            "小绘精灵今天又刷屏了",
        ):
            self.assertNotEqual(Room().observe(text, "a", 0).action, "summon", text)
        self.assertEqual(Room().observe("小绘呢", "a", 0, other=True).action, "listen")

    def test_wake_cooldown_and_quiet(self):
        r = Room()
        self.assertEqual(r.observe("小绘闭嘴", "a", 0).action, "mute")
        self.assertEqual(r.observe("我好累啊", "b", 100, roll=0).action, "listen")
        self.assertEqual(r.observe("小绘呢", "b", 101).action, "summon")
        self.assertEqual(r.observe("小绘呢", "c", 102).action, "repeat")
        self.assertEqual(r.observe("我刚下班", "b", 301, roll=0).action, "listen")
        self.assertEqual(
            r.observe("显卡怎么选", "b", 302, direct=True).action, "direct"
        )
        self.assertEqual(r.observe("我刚下班", "b", 2800, roll=0).action, "life")
        self.assertEqual(Room().observe("小绘太吵了", "a", 0).action, "mute")
        self.assertEqual(
            Room().observe("小绘，工作好烦", "a", 0, direct=True).action, "direct"
        )

    def test_conversation_priority(self):
        for text in (
            "装机好累啊",
            "显卡哪个好？",
            "这个主板怎么装",
            "刚改完这个nginx配置",
            "晚安我下了",
            "我密码是多少？",
            "发完晚饭图我去睡了",
        ):
            self.assertEqual(
                Room().observe(text, "a", 1, roll=0).action, "listen", text
            )
        for text in (
            "今晚加班到好晚",
            "下班回来好累",
            "我想吃火锅了",
            "有没有人一起去看星星",
        ):
            self.assertGreaterEqual(
                Room().observe(text, "a", 1, roll=0).delay, 60, text
            )
        # A question need not go unanswered for a whole minute.
        for text in ("有人在吗？", "这期CP到底搬去哪里了"):
            d = Room().observe(text, "a", 1, roll=0)
            self.assertEqual(d.action, "unanswered")
            self.assertTrue(8 <= d.delay <= 28)
        self.assertEqual(
            Room().observe("哈哈哈哈", "a", 1, direct=True, quoted_bot=True).action,
            "nod",
        )
        self.assertEqual(
            Room().observe("那你去搜搜看", "a", 1, direct=True, quoted_bot=True).action,
            "direct",
        )

    def test_bridge_needs_interleaving(self):
        r = Room()
        for i, text in enumerate(
            ["下班没", "晚饭吃什么", "我还在上班", "晚饭打算吃面"]
        ):
            d = r.observe(text, str(i % 2), i, roll=0)
        self.assertEqual(d.action, "bridge")
        self.assertEqual(len(d.threads), 2)
        self.assertIn("我还在上班", r.prompt(d, 30))
        self.assertTrue(12 <= d.delay <= 40)
        for i in range(8):
            r.observe("上班真开心", str(i % 3), i + 4, roll=1)
        self.assertEqual(r.observe("我刚下班", "b", 12, roll=0.1).action, "listen")

    def test_jokes_have_context_and_decay(self):
        r = Room()
        r.observe("上号！", "a", 1)
        self.assertTrue(r.observe("你好话唠", "a", 3, roll=0.1, direct=True).allow_joke)
        r.said(4, "好嘛，那我给你加护甲。")
        self.assertFalse(r.observe("开黑呀", "a", 5, roll=0, direct=True).allow_joke)
        self.assertFalse(
            r.observe("你好话唠", "a", 905, roll=0, direct=True).allow_joke
        )
        r.observe("上号！", "a", 906)
        r.observe("主板哪个好", "b", 907)
        self.assertFalse(
            r.observe("你好话唠", "a", 908, roll=0, direct=True).allow_joke
        )
        self.assertFalse(
            r.observe("上号打原神", "a", 909, roll=0, direct=True).allow_joke
        )

    def test_attempt_budget_and_silent_skip(self):
        r = Room()
        r.attempts.extend([12, 740])
        self.assertFalse(r.can_offer(1700, 720, 2))
        self.assertTrue(r.can_offer(3612, 720, 2))
        self.assertFalse(r.can_offer(4000, 720, 0))
        self.assertFalse(accept_chime("SKIP", False))
        self.assertFalse(accept_chime("星芒咖啡来一杯？", False))
        self.assertFalse(accept_chime("群友1：呀", True))
        self.assertTrue(accept_chime("你也赶上末班车了呀。", False))


class Images(unittest.IsolatedAsyncioTestCase):
    def test_cross_thread(self):
        c = RecentPictures()
        c.add("a", "10", "A", 20, ["A"])
        c.add("a", "20", "B", 30, ["B"])
        c.add("b", "10", "A", 21, ["C"])
        for phrase in ("她是谁", "刚才那个呢", "那你去搜搜看", "这图里是啥角色"):
            self.assertEqual(c.resolve("a", "A", 40, phrase).refs, ("A",))
        self.assertIsNone(c.resolve("a", "D", 42, "这图是什么"))
        self.assertEqual(c.resolve("a", "A", 43, "", quote_id="20").refs, ("B",))
        self.assertEqual(c.resolve("a", "A", 44, "这是谁").refs, ("B",))
        self.assertEqual(c.resolve("b", "A", 45, "她是谁").refs, ("C",))
        self.assertIsNone(c.resolve("b", "B", 50, "你在干嘛"))
        self.assertIsNone(c.resolve("a", "A", 660, "她是谁", quote_id="20"))
        self.assertFalse(c.items)

    def test_native_id_and_noise(self):
        buf = SimpleNamespace(
            _record_ids={"g": ["a", "b"]},
            raw_records={"g": ["[Image: 正确[标题]和编号] [At: 甲]", "[Image: 无关]"]},
        )
        ctx = SimpleNamespace(
            get_registered_star=lambda _: SimpleNamespace(
                star_cls=SimpleNamespace(group_chat_context=buf)
            )
        )
        ev = SimpleNamespace(
            unified_msg_origin="g", get_extra=lambda *_: "a", get_messages=list
        )
        self.assertEqual(group_caption(ctx, ev), "正确[标题]和编号")
        ev.get_extra = lambda *_: "expired"
        self.assertEqual(group_caption(ctx, ev), "")
        label = "[Image: " + "重复说明" * 80 + "，发饰是蓝绿蝴蝶结，编号A317]"
        self.assertIn("蓝绿蝴蝶结", compact_image_blocks(label, 90))

    async def test_failed_capture_keeps_caption(self):
        c = RecentPictures()
        image = SimpleNamespace(convert_to_base64=AsyncMock(side_effect=OSError()))
        await c.capture("a", "1", "A", [image], "图注", 1)
        self.assertEqual(c.resolve("a", "A", 4, "这是谁").caption, "图注")
        for i in range(2, 12):
            c.add("a", str(i), "A", i, ["Z"])
        self.assertEqual(len(c.items), 8)


class FakeEvent:
    def __init__(self, text, group="A"):
        self.message_str = text
        self.unified_msg_origin = group
        self.is_at_or_wake_command = False
        self.extra = {}
        self.block = False

    def get_extra(self, k, default=None):
        return self.extra.get(k, default)

    def set_extra(self, k, v):
        self.extra[k] = v

    def should_call_llm(self, v):
        self.block = v

    def get_messages(self):
        return [SimpleNamespace(text=self.message_str)]

    def get_group_id(self):
        return self.unified_msg_origin

    def get_sender_id(self):
        return "sender"

    def get_self_id(self):
        return "bot"

    def get_result(self):
        return None

    def is_stopped(self):
        return False


class EventTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Narrow doubles for testing the timing path with no network, QQ or AstrBot process.
        mods = {
            k: ModuleType(k)
            for k in [
                "astrbot",
                "astrbot.api",
                "astrbot.api.message_components",
                "astrbot.core.star.session_llm_manager",
                "astrbot.core.star.session_plugin_manager",
            ]
        }
        api = mods["astrbot.api"]
        mods["astrbot"].api = api
        api.logger = SimpleNamespace(warning=print)
        comp = mods["astrbot.api.message_components"]
        api.message_components = comp
        comp.Plain = SimpleNamespace
        comp.At = comp.AtAll = comp.Reply = comp.Face = type("Extra", (), {})
        self.enabled = AsyncMock(return_value=True)
        mods[
            "astrbot.core.star.session_llm_manager"
        ].SessionServiceManager = SimpleNamespace(
            is_session_enabled=self.enabled, is_llm_enabled_for_session=self.enabled
        )
        mods[
            "astrbot.core.star.session_plugin_manager"
        ].SessionPluginManager = SimpleNamespace(
            is_plugin_enabled_for_session=self.enabled
        )
        with patch.dict(sys.modules, mods):
            cls = importlib.import_module(
                "xiaohui.participation"
            ).Participation
        self.active = {
            "enable": True,
            "method": "possibility_reply",
            "possibility_reply": 0,
            "whitelist": ["A", "B"],
        }
        self.context = SimpleNamespace(
            get_config=lambda **_: {
                "provider_settings": {"enable": True},
                "provider_ltm_settings": {"active_reply": self.active},
            },
            get_current_chat_provider_id=AsyncMock(return_value="hy"),
            llm_generate=AsyncMock(
                return_value=SimpleNamespace(completion_text="累了一天，先吃点热的吧。")
            ),
        )
        self.social = cls(
            self.context, {"smart_participation": True, "chime_provider_id": "hy"}
        )

    def start(self, text, group="A"):
        e = FakeEvent(text, group)
        with patch("xiaohui.social.random.random", return_value=0):
            self.social.begin(e, "")
        return e

    def deliver(
        self,
        event,
        text="诶，前辈突然这么说，我有点不好意思了……不过被惦记着的感觉，挺好的。",
    ):
        event.set_extra("_xh_dialog_cid", "chat")
        self.social.delivered(event, text)

    def open_dialogue(self):
        self.context.conversation_manager = SimpleNamespace(
            get_curr_conversation_id=AsyncMock(return_value="chat"),
            get_conversation=AsyncMock(return_value=SimpleNamespace(cid="chat")),
        )
        e = FakeEvent("我喜欢你")
        e.is_at_or_wake_command = True
        self.social.begin(e, "")
        self.deliver(e)

    async def test_screenshot_replay(self):
        self.open_dialogue()
        self.social.windows["A"][-1].opened -= 26
        self.social.rooms["A"].last_bot -= 26
        e = FakeEvent("")
        e.get_sender_id = lambda: "other"
        e.get_messages = lambda: [object()]
        self.social.begin(e, "")
        reply = self.start("你都不说喜欢我😡我讨厌你")
        self.assertFalse(reply.is_at_or_wake_command)
        reply.session_id = "A"
        reply.request_llm = lambda **kw: kw
        self.assertEqual(reply.get_extra("_xh_decision").action, "followup")
        request = await self.social.request_followup(reply)
        self.assertEqual(request["conversation"].cid, "chat")
        self.assertEqual(request["prompt"], reply.message_str)
        self.assertFalse(await self.social.reply(reply))
        self.assertEqual(self.social.rooms["A"].counters["continued"], 1)
        self.assertFalse(self.social.rooms["A"].attempts)
        self.deliver(reply, "我只是不好意思呀。")
        next_reply = self.start("那你呢")
        self.assertEqual(next_reply.get_extra("_xh_decision").action, "followup")
        self.deliver(next_reply, "好呀。")
        self.assertIsNone(self.start("那你呢").get_extra("_xh_previous"))
        self.context.llm_generate.assert_not_called()

    async def test_changed_conversation_or_muted_session(self):
        self.open_dialogue()
        self.context.conversation_manager.get_curr_conversation_id.return_value = (
            "different"
        )
        e = self.start("你怎么不说话了")
        self.assertIsNotNone(e.get_extra("_xh_previous"))
        self.assertIsNone(await self.social.request_followup(e))
        self.open_dialogue()
        e = self.start("我讨厌你")
        self.enabled.return_value = False
        self.assertIsNone(await self.social.request_followup(e))
        self.context.conversation_manager.get_curr_conversation_id.assert_not_called()

    async def test_no_followup_without_delivered_turn(self):
        self.open_dialogue()
        self.assertIsNone(self.start("我喜欢你", "B").get_extra("_xh_previous"))
        self.start("/help")
        self.assertIsNone(self.start("那你呢").get_extra("_xh_previous"))
        self.open_dialogue()
        self.start("闭嘴")
        self.assertIsNone(self.start("那你呢").get_extra("_xh_previous"))
        self.assertGreater(self.social.rooms["A"].quiet_until, 0)

    async def test_instant_and_disabled(self):
        a = self.start("怎么好久不见小绘精灵说话了")
        self.assertTrue(a.block)
        self.assertIn("前辈", await self.social.reply(a))
        self.assertFalse(await self.social.reply(self.start("小绘呢")))
        self.assertFalse(await self.social.reply(self.start("小绘呢", "C")))
        self.enabled.return_value = False
        self.assertFalse(await self.social.reply(self.start("小绘呢", "B")))
        self.context.llm_generate.assert_not_called()
        self.active["possibility_reply"] = 0.01
        self.assertFalse(self.social.enabled(a))

    async def test_new_message_cancels_only_its_room(self):
        a = self.start("下班了好累")
        b = self.start("下班了好累", "B")
        run = asyncio.create_task(self.social.reply(a))
        self.start("快去吃个饭")
        self.assertFalse(await asyncio.wait_for(run, 1))
        self.assertFalse(b.extra["_xh_gate"].is_set())
        self.social.close()
        self.assertTrue(b.extra["_xh_gate"].is_set())
        self.context.llm_generate.assert_not_called()

    async def test_quiet_then_only_pinned_provider(self):
        from dataclasses import replace

        a = self.start("下班了好累")
        a.extra["_xh_decision"] = replace(a.extra["_xh_decision"], delay=0.001)
        self.assertIn("热的", await self.social.reply(a))
        self.context.llm_generate.assert_awaited_once()
        b = self.start("下班了好累", "B")
        b.extra["_xh_decision"] = replace(b.extra["_xh_decision"], delay=0.001)
        self.context.get_current_chat_provider_id.return_value = "other"
        self.assertFalse(await self.social.reply(b))
        self.context.llm_generate.assert_awaited_once()

    async def test_cancel_after_generation_started(self):
        from dataclasses import replace

        async def generate(**kwargs):
            self.start("小绘先别说话")
            return SimpleNamespace(completion_text="晚安")

        self.context.llm_generate.side_effect = generate
        e = self.start("下班了好累")
        e.extra["_xh_decision"] = replace(e.extra["_xh_decision"], delay=0.001)
        self.assertFalse(await self.social.reply(e))
        self.assertEqual(len(self.social.rooms["A"].attempts), 1)
