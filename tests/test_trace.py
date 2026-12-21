import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from xiaohui.observatory import Observatory
from xiaohui.planner import Planner
from xiaohui.review import ReviewStore, scrub, scrub_name
from xiaohui.review_hooks import _lookup_note
from xiaohui.trace import KEY, blame, cost, mark, tidy


class Event:
    def __init__(self, **extra):
        self.extra = extra

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value


class TraceTests(unittest.TestCase):
    def test_errors_become_fixed_words(self):
        class AuthenticationError(Exception):
            status_code = 401

        for exc, word in (
            (RuntimeError("Error code: 429 - {'code': 'insufficient_quota'}"), "额度用完"),
            (RuntimeError("Error code: 429 - slow down"), "被限流"),
            (AuthenticationError("bad key sk-secret123456"), "鉴权失败"),
            (ValueError("Provider small not found"), "找不到模型"),
            (ConnectionResetError("Connection reset"), "连不上服务"),
            (RuntimeError("HTTP 503"), "服务出错"),
            (RuntimeError("the prompt is 500 tokens, 401 of them cached"), ""),
            (KeyError("choice"), ""),
        ):
            self.assertEqual(blame(exc), word, exc)

    def test_cost_counts_only_real_numbers(self):
        usage = NS(input_other=10, input_cached=200, output=5)
        self.assertEqual(cost(NS(usage=usage)), 215)
        for odd in (None, NS(), NS(usage=None), NS(usage=NS(input_other="9", output=True))):
            self.assertEqual(cost(odd), 0)

    def test_steps_kept_on_the_event(self):
        event = Event()
        mark(event, "views", 4000, add=True)
        mark(event, "views", 800, add=True)
        mark(event, "planner", 300, tokens=250, fault="被限流")
        mark(event, "planner", 350, tokens=260)
        self.assertEqual(event.extra[KEY]["views"]["ms"], 4800)
        self.assertEqual(
            tidy(event.extra[KEY]), {"views": {"ms": 4800}, "planner": {"ms": 350, "tokens": 260}}
        )

    def test_only_known_shapes_are_stored(self):
        self.assertEqual(tidy(None), {})
        self.assertEqual(
            tidy({"views": {"ms": -5, "tokens": "9", "note": "长" * 200, "raw": "x"}, "secret": {"ms": 1}, "send": 3}),
            {"views": {"ms": 0, "note": "长" * 80}},
        )

    def test_lookup_note_names_the_sources(self):
        tried = (("web_search_tavily", "rate_limit"), ("web_search_bocha", "empty"))
        event = Event(_xh_search_tried=tried)
        self.assertEqual(
            _lookup_note(event, "web_search_bing"), "Tavily 被限流；博查 没有结果，换到必应"
        )
        self.assertEqual(_lookup_note(event, ""), "Tavily 被限流；博查 没有结果")
        self.assertEqual(_lookup_note(Event(), "web_search_bing"), "")


class NameRedactionTests(unittest.TestCase):
    def test_versions_and_model_names_survive(self):
        for name in (
            "v0.5.5 · 8412907bb1e4",
            "v0.5.5 · 123456789012",
            "claude-3-5-sonnet-20241022",
            "openai_chat_completion/accounts/some-vendor/models/a-rather-long-model-name-20260101",
        ):
            self.assertEqual(scrub_name(name), name)
            self.assertIn("[隐去]", scrub(name) + scrub("QQ 7654321"))
        for leak in (
            "sk-abcdef1234567890",
            "https://host.example/v1?key=1",
            "model token=abcdef",
            "someone@example.com",
            "A1b2" * 13,
        ):
            self.assertNotIn(leak, scrub_name(leak))
        self.assertEqual(scrub_name(None), "")
        self.assertEqual(len(scrub_name("m" * 40 + "/" + "n" * 40, 60)), 60)

    def test_summary_and_detail_show_whole_names(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        store = ReviewStore(folder, {"enable_review": True, "review_groups": ["A"]}, None)
        row = {
            "at": time.time(),
            "text": "加我 7654321",
            "nickname": "小智",
            "kind": "direct",
            "stage": "已发送",
            "reason": "点名",
            "model": "claude-3-5-sonnet-20241022",
            "vision_model": "vision-20250101",
            "prompt_version": "v0.5.5 · 8412907bb1e4",
            "trace": {"requests": {"ms": 1200, "tokens": 90}, "other": {"ms": 1}},
        }
        store.capture("demo:GroupMessage:A", "A", "群", row)

        def api(action, **body):
            found = store.handle("alice", dict(action=action, **body))
            self.assertTrue(found["ok"], found)
            return found

        room = api("groups")["groups"][0]["id"]
        item = api("detail", group=room, id=row["id"])["item"]
        self.assertEqual(item["model"], row["model"])
        self.assertEqual(item["vision_model"], row["vision_model"])
        self.assertEqual(item["prompt_version"], row["prompt_version"])
        self.assertEqual(item["trace"], {"requests": {"ms": 1200, "tokens": 90}})
        self.assertNotIn("7654321", item["text"])
        saved = api(
            "save", group=room, id=row["id"], revision=0, decision_score=4, preferred="好", approved=True
        )
        self.assertEqual(saved["item"]["revision"], 1)
        line = api("summary", group=room)["items"][0]
        self.assertEqual((line["model"], line["variant"]), (row["model"], row["prompt_version"]))
        self.assertNotIn("trace", api("export", group=room)["jsonl"])


class PlannerCostTests(unittest.IsolatedAsyncioTestCase):
    async def test_verdict_carries_time_tokens_and_fault(self):
        usage = NS(input_other=240, input_cached=50, output=3)
        ctx = NS(
            llm_generate=AsyncMock(return_value=NS(completion_text="ask", usage=usage)),
            decision=NS(choose=AsyncMock(return_value=NS(choice="play"))),
        )
        self.assertIsNone((await Planner(ctx, {}, Observatory()).choose("g", "x")).ms)
        cfg = {"planner_mode": "llm", "planner_provider_id": "small", "planner_hourly_limit": 3}
        planner = Planner(ctx, cfg, Observatory())
        good = await planner.choose("g", "x")
        self.assertEqual((good.action, good.tokens, good.fault), ("ask", 293, ""))
        self.assertGreaterEqual(good.ms, 0)
        ctx.llm_generate.return_value = NS(completion_text="随便聊聊", usage=usage)
        self.assertEqual((await planner.choose("g", "x")).tokens, 293)
        ctx.llm_generate.side_effect = RuntimeError("Error code: 429 insufficient_quota")
        bad = await planner.choose("g", "x")
        self.assertEqual((bad.reason, bad.tokens, bad.fault), ("planner_error", 0, "额度用完"))
        over = await planner.choose("g", "x")
        self.assertEqual((over.reason, over.ms), ("planner_limit", None))
        judge = Planner(ctx, {**cfg, "planner_mode": "decision"}, Observatory())
        self.assertEqual((await judge.choose("g", "x")).tokens, 0)


if __name__ == "__main__":
    unittest.main()
