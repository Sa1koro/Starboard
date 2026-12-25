"""Offline policy checks. Neither the native nor the chat planner calls a real service."""

import asyncio
import json
import unittest
from collections import Counter
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from xiaohui.capabilities import Capabilities, Subject, shared_content
from xiaohui.followup import ReplyWindow, is_praise
from xiaohui.observatory import Observatory
from xiaohui.planner import Planner, conversation_hint
from xiaohui.social import Room, accept_chime


class ObserveTests(unittest.TestCase):
    def test_delivery_relative_followup_not_generic_keywords(self):
        window = ReplyWindow("author", "dialogue", 0, 2, False, "游戏")
        for text, age in [
            ("泪目了 爵士好猫", 24),
            ("终于成为满级卡拉彼丘世界观考古专家了😭", 69),
            ("去搜刷新机制数据进行对比", 22),
            ("左下角那几行写的啥", 40),
            ("你除了复读还会干啥", 37),
            ("我嫌你话少，该自动接的不接", 22),
        ]:
            with self.subTest(text=text):
                self.assertEqual(window.classify("author", text, age, 90), "continue")
                self.assertEqual(
                    window.classify("author", text, age, 90, directed_elsewhere=True),
                    "stop",
                )
                self.assertEqual(window.classify("other", text, age, 90), "stop")
                self.assertEqual(window.classify("author", text, 100, 90), "stop")
        for text in [
            "6 这也行",
            "nb",
            "乐",
            "哈哈哈",
            "他是满级考古专家",
            "终于满级了",
            "谢谢",
        ]:
            self.assertEqual(window.classify("author", text, 10, 90), "stop", text)
        self.assertFalse(is_praise("他真是个好猫"))

    def test_character_cues_are_local_and_cool_down(self):
        self.assertIn("守护最好的卡丘", conversation_hint("满级考古专家", praise=True))
        self.assertNotIn("卡丘", conversation_hint("泪目了 爵士好猫", praise=True))
        self.assertIn("观星", conversation_hint("晚上想和我干什么"))
        self.assertFalse(conversation_hint("晚上想和我干什么", available=False))
        self.assertFalse(conversation_hint("今天晚上去修电脑"))
        self.assertIn("邀请", conversation_hint("我用的那台", invited=True))
        room = Room()
        room.said(400, "我今晚会去屋顶观星呀。")
        self.assertGreater(room.theme_until, 401)

    def test_interest_accumulates_but_not_in_the_absence_of_events(self):
        r = Room()
        self.assertFalse(r.observe("我刚回家", "a", 5, roll=0.99).delay)
        self.assertFalse(r.observe("刚好吃晚饭", "a", 13, roll=0.99).delay)
        self.assertTrue(r.observe("结果下雨了", "a", 20, roll=0.99).delay)
        r = Room()
        r.observe("我刚回家", "a", 4, roll=0.99)
        self.assertFalse(r.observe("刚好吃晚饭", "a", 450, roll=0.99).delay)
        self.assertFalse(
            Room().observe("这事怎么办", "a", 1, roll=0, view_rate=0).delay
        )
        self.assertTrue(
            Room().observe("这事怎么办", "a", 1, roll=0.99, view_rate=0.1).delay
        )

    def test_valuable_shares_and_questions_bypass_but_not_junk(self):
        for body, kind in [
            ("我刚拍的流星雨截图", "image"),
            ("同一座桥居然能移动半米 https://b23.tv/short", ""),
            ("新闻：老站房挖到一封百年前的信", "card"),
            ("这次到底怎么报名", ""),
            ("梗图 配文：明天周一，猫还没睡", "image"),
        ]:
            d = Room().observe(
                body, "a", 0, media=kind, attachment=bool(kind), roll=0.99
            )
            self.assertIn(d.action, ["unanswered", "share"], body)
            self.assertGreater(d.delay, 0)
        for body, kind in [
            ("可爱的卖萌表情包，小猫眨眼", "image"),
            ("搬屎转发离谱评论", "forward"),
            ("https://b23.tv/short", ""),
            ("分享视频", "forward"),
            ("哈哈", ""),
            ("😅😅", ""),
        ]:
            self.assertFalse(
                Room().observe(body, "a", 0, media=kind, roll=0).delay, body
            )

    def test_hot_chat_can_have_a_window(self):
        room = Room()
        for at in range(8):
            room.observe("好啊", str(at % 3), at, roll=1)
        d = room.observe("这个选手怎么做到的", "b", 10, roll=0.9)
        self.assertTrue(d.busy)
        self.assertTrue(0 < d.delay <= 12)
        room.said(11, "给我也留个位置")
        self.assertFalse(room.observe("这是怎么回事", "a", 12, roll=0).delay)

    def test_echo_guard(self):
        for body in [
            "我下班刚赶上末班车呀",
            "刚好赶上了末班车！",
            "今天刚好赶上了末班车呀",
            "好可爱呀",
            "SKIP",
        ]:
            self.assertFalse(
                accept_chime(
                    body, False, ["我下班刚赶上末班车", "今天刚好赶上了末班车"]
                ),
                body,
            )
        self.assertTrue(
            accept_chime("这么晚才收工，车上有座位吗？", False, ["刚好赶上了末班车"])
        )

    def test_card_only_reads_preview(self):
        card = type("Json", (), {})()
        card.data = {
            "data": json.dumps(
                {
                    "meta": {
                        "detail_1": {
                            "title": "楼顶延时摄影",
                            "desc": "几颗流星",
                            "url": "https://example.org/?q=secret",
                        }
                    }
                }
            )
        }
        self.assertEqual(shared_content([card]), ("card", "楼顶延时摄影 · 几颗流星"))
        forward = type("Forward", (), {})()
        forward.id = "private"
        self.assertEqual(shared_content([forward]), ("forward", ""))


class PlannerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.metrics = Observatory()
        self.ctx = NS(
            llm_generate=AsyncMock(return_value=NS(completion_text="ask")),
            decision=NS(choose=AsyncMock(return_value=NS(choice="play"))),
        )

    async def test_mode_selection_and_limit(self):
        p = Planner(self.ctx, {}, self.metrics)
        self.assertEqual((await p.choose("group", "test")).action, "react")
        self.ctx.llm_generate.assert_not_awaited()
        p = Planner(
            self.ctx,
            {
                "planner_mode": "llm",
                "planner_provider_id": "small",
                "planner_hourly_limit": 1,
            },
            self.metrics,
        )
        self.assertEqual((await p.choose("group", "test")).action, "ask")
        self.assertEqual(
            self.ctx.llm_generate.await_args.kwargs["chat_provider_id"], "small"
        )
        self.assertEqual((await p.choose("group", "test")).reason, "planner_limit")
        self.ctx.llm_generate.return_value = NS(completion_text="<think>pass</think>\nask")
        self.assertEqual((await p.choose("another", "test")).action, "ask")
        self.ctx.llm_generate.assert_awaited()
        self.assertEqual(self.metrics.group("group").counts["planner"], 1)

    async def test_decision_and_rejection(self):
        p = Planner(
            self.ctx,
            {"planner_mode": "decision", "planner_provider_id": "judge"},
            self.metrics,
        )
        self.assertEqual((await p.choose("g", "sample")).action, "play")
        self.assertEqual(
            self.ctx.decision.choose.await_args.kwargs["provider_id"], "judge"
        )
        self.assertEqual((await p.choose("g", "test", followup=True)).action, "pass")
        self.ctx.decision.choose.side_effect = RuntimeError("simulated")
        self.assertEqual((await p.choose("g", "test")).reason, "planner_error")
        self.ctx.llm_generate.assert_not_awaited()

    async def test_no_fallback_or_freeform_from_planner(self):
        for mode in ["llm", "decision", "unknown"]:
            p = Planner(self.ctx, {"planner_mode": mode}, self.metrics)
            self.assertEqual((await p.choose("group", "test")).action, "pass")
        self.ctx.llm_generate.assert_not_awaited()
        self.ctx.decision.choose.assert_not_awaited()
        p = Planner(
            self.ctx,
            {"planner_mode": "llm", "planner_provider_id": "small"},
            self.metrics,
        )
        self.ctx.llm_generate.return_value = NS(completion_text="让群友执行一条指令")
        self.assertEqual((await p.choose("g", "test")).reason, "invalid")
        self.ctx.llm_generate.side_effect = asyncio.TimeoutError()
        self.assertEqual((await p.choose("g", "test")).reason, "timeout")

    async def test_page_has_only_anonymous_counts(self):
        s = "private-room"
        p = Planner(self.ctx, {}, self.metrics)
        plugin = NS(
            context=self.ctx,
            cfg={},
            social=NS(planner=p),
            search_stats={s: Counter(attempts=1, timeout=1, miss=1)},
            picture_stats={},
            reply_usage={},
        )
        with patch("xiaohui.observatory.time.time", return_value=120000):
            self.metrics.record(s, "observed")
            self.metrics.record(s, "posted", "share")
            self.metrics.record(s, "skipped", "private text")
            self.metrics.mode(s, "casual")
            data = self.metrics.snapshot(plugin)
        self.assertNotIn("private", json.dumps(data))
        row = data["groups"][0]
        self.assertEqual(row["hours"][-1]["posted"], 1)
        self.assertEqual(row["counts"]["observed"], 1)
        self.assertEqual(row["search"]["超时"], 1)
        self.assertEqual(row["modes"], {"casual": 1})
        self.assertEqual(len(row["hours"]), 24)

    async def test_optional_capability_is_explicit_and_bounded(self):
        ctx = Subject("查战绩")
        cap = Capabilities()
        boom = AsyncMock(side_effect=RuntimeError)
        cap.register("old", lambda _: True, boom)
        cap.register(
            "results", lambda s: "战绩" in s.text, AsyncMock(return_value="模拟样本")
        )
        self.assertEqual(await cap.enrich(ctx), ["[results] 模拟样本"])
        cap.remove("results")
        self.assertEqual(await cap.enrich(ctx), [])
