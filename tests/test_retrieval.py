import unittest
from collections import Counter
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from xiaohui.retrieval import (
    AUTO,
    DIRECT,
    FOLLOW,
    LOCAL,
    PRIVATE,
    WEB,
    compact_hits,
    decide,
    prepare_search,
)


class DecideTests(unittest.TestCase):
    def test_short_public_requests(self):
        for q in [
            "hy4 flash和qwen4-35B-A3B哪个更智能？",
            "Qwen4出了没有",
            "现在 Gemini 4 Argon 多少钱",
            "今天有什么新闻",
            "查一下今天深圳天气",
            "最近有什么新模型",
        ]:
            plan = decide(q)
            self.assertEqual(plan.kind, WEB, q)
            self.assertTrue(plan.query and plan.assistant)
        self.assertIn(
            "官方模型卡", decide("hy4 flash和qwen4-35B-A3B哪个更智能？").query
        )

    def test_boundaries(self):
        for text in [
            "翻译这段话",
            "帮我润色一下这段话",
            "别搜，Qwen4出了没有",
            "就按我给的模型跑分对比一下",
            "今天下雨了",
            "这图里是啥角色",
        ]:
            self.assertEqual(decide(text).kind, DIRECT, text)
        self.assertEqual(decide("这次更新改了什么", proactive=True).kind, DIRECT)
        self.assertEqual(decide("你最近好吗").kind, AUTO)
        self.assertEqual(decide("我昨天把ds4.1f，hy4f都整到限制了").kind, AUTO)
        self.assertEqual(decide("守护星芒三觉有什么效果", lore=True).kind, LOCAL)
        self.assertEqual(decide("星芒咖啡怎么不迭代", lore=True).kind, LOCAL)
        self.assertEqual(decide("卡丘新赛季官方公告改了什么", lore=True).kind, WEB)
        for text in [
            "那你去搜搜看",
            "帮我查一下这个",
            "今晚天气如何",
            "查一下那张图的角色",
        ]:
            self.assertEqual(decide(text).kind, FOLLOW, text)

    def test_no_sensitive_query(self):
        for q in [
            "这个项目为啥报 429",
            "帮我查查我的余额",
            "搜索 192.168.1.5 的报错",
            "搜搜群友最近聊的事",
            "帮我搜一下 API_KEY=abcdef",
            "帮我查下密钥",
            "搜一下我的手机号",
            "搜索 test@example.com",
            "小绘，我司现在的模型价格多少",
        ]:
            r = decide(q)
            self.assertEqual(r.kind, PRIVATE, q)
            self.assertFalse(r.query)

    def test_rank_and_limit(self):
        text = (
            "## Search Results (3 results)\n### 1. 个人评论\n- **URL**: https://blog.example.com/one\n"
            + "评论" * 4000
            + "\n### 2. 发布说明\n- **URL**: https://huggingface.co/Qwen/Qwen4-35B-A3B\nQwen4 模型卡和日期信息\n### 3. 重复结果\n- **URL**: https://blog.example.com/one\n更多不相关结果可忽略。"
        )
        hits = compact_hits(text, "Qwen4")
        self.assertLessEqual(len(hits), 2700)
        self.assertTrue(hits.startswith("发布说明"))
        self.assertEqual(hits.count("blog.example.com/one"), 1)
        for bad in [
            "错误：请求失败 https://anysearch.net/",
            "error: Permission denied.",
            "没有结果",
            "",
        ]:
            self.assertFalse(compact_hits(bad, "Qwen"))


ONLY = ("anysearch_search",)


class FakeTools:
    def __init__(self):
        self.tools = [
            NS(name=n, active=True)
            for n in [
                "anysearch_search",
                "anysearch_extract",
                "anysearch_batch_search",
                "web_search_tavily",
                "tavily_extract_web_page",
                "recall_group_memory",
            ]
        ]

    def get_tool(self, name):
        return next((t for t in self.tools if t.name == name), None)


class SearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.event = NS(is_stopped=lambda: False, set_extra=lambda k, v: None)
        self.tools = FakeTools()
        self.stats = Counter()
        self.req = NS(func_tool=self.tools, extra_user_content_parts=[])
        self.runner = AsyncMock(
            return_value="### 1. Qwen4 官网\n- **URL**: https://qwen.ai/news\n发布了全新模型。"
        )

    async def test_single_prefetch_is_temporary(self):
        plan = decide("Qwen4出了没有")
        note = await prepare_search(
            None,
            self.event,
            self.req,
            plan,
            self.stats,
            runner=self.runner,
            sources=ONLY,
        )
        self.runner.assert_awaited_once_with(
            None, self.event, self.tools.get_tool("anysearch_search"), plan.query
        )
        self.assertIn("同条件", note)
        self.assertEqual(self.stats["hits"], 1)
        self.assertTrue(self.req.extra_user_content_parts[0]["_no_save"])
        self.assertIn("qwen.ai", self.req.extra_user_content_parts[0]["text"])
        self.assertEqual(
            [x.name for x in self.req.func_tool.tools], ["recall_group_memory"]
        )
        self.assertEqual(len(self.tools.tools), 6)

    async def test_no_web_keeps_other_tools(self):
        await prepare_search(
            None,
            self.event,
            self.req,
            decide("别搜"),
            self.stats,
            runner=self.runner,
            sources=ONLY,
        )
        self.runner.assert_not_called()
        self.assertFalse(self.req.func_tool.get_tool("web_search_tavily"))
        self.assertTrue(self.req.func_tool.get_tool("recall_group_memory"))

    async def test_missing_or_denied(self):
        self.req.func_tool = None
        note = await prepare_search(
            None,
            self.event,
            self.req,
            decide("Qwen4出了没有"),
            self.stats,
            runner=self.runner,
            sources=ONLY,
        )
        self.runner.assert_not_called()
        self.assertIn("未能核实", note)
        self.req.func_tool = self.tools
        self.runner.return_value = "error: Permission denied."
        await prepare_search(
            None,
            self.event,
            self.req,
            decide("Qwen4出了没有"),
            self.stats,
            runner=self.runner,
            sources=ONLY,
        )
        self.assertFalse(self.req.extra_user_content_parts)
        self.assertFalse(self.req.func_tool.get_tool("anysearch_search"))

    async def test_timeout(self):
        self.runner.side_effect = TimeoutError
        await prepare_search(
            None,
            self.event,
            self.req,
            decide("Qwen4出了没有"),
            self.stats,
            runner=self.runner,
            sources=ONLY,
        )
        self.assertEqual(self.stats["timeout"], 1)
        self.assertEqual(self.stats["miss"], 1)
        self.runner.assert_awaited_once()
