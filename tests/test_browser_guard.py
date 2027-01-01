import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from xiaohui.browser_guard import BrowserGuard

ERROR = "会话数已达上限或页面创建失败"


class BrowserGuardTests(unittest.TestCase):
    def setUp(self):
        self.guard = BrowserGuard()
        self.browser = NS(name="browse_web", active=True)
        self.search = NS(name="web_search", active=True)
        self.other = NS(name="browse_local_page", active=False)
        self.shared = NS(tools=[self.browser, self.search, self.other])

    def turn(self, group="a", pid="local/Qwen4-35B", extension=None):
        req = NS(func_tool=self.shared)
        extra = {
            "_xh_provider": pid,
            "_xh_recovery_request": req,
            "_xh_extension": extension,
        }
        event = NS(
            unified_msg_origin="demo:GroupMessage:" + group,
            get_group_id=lambda: group,
            get_extra=extra.get,
        )
        return event, req

    @patch("xiaohui.browser_guard.time.monotonic")
    def test_browser_pauses_for_this_group_and_recovers_after_one_minute(self, now):
        now.return_value = 30
        event, req = self.turn()
        result = NS(content=[NS(type="text", text=ERROR)])
        self.assertTrue(self.guard.observe(event, self.browser, result))
        self.assertEqual(req.func_tool.tools, [self.search, self.other])
        self.assertIs(req.func_tool.tools[0], self.search)
        self.assertEqual(result.content[0].text, ERROR)
        self.assertTrue(self.browser.active)
        self.assertEqual(self.shared.tools, [self.browser, self.search, self.other])
        self.assertFalse(self.other.active)
        now.return_value = 89.9
        upcoming, request = self.turn()
        self.assertEqual(self.guard.prepare(upcoming, request), 1)
        self.assertEqual(request.func_tool.tools, [self.search, self.other])
        self.assertEqual(self.guard.prepare(upcoming, request), 0)
        for event, req in (
            self.turn(group="b"),
            self.turn(group=""),
            self.turn(pid="local/Qwen4-other"),
            self.turn(pid="local/other"),
            self.turn(extension="library"),
        ):
            self.assertEqual(self.guard.prepare(event, req), 0)
            self.assertIs(req.func_tool, self.shared)
        now.return_value = 90
        event, req = self.turn()
        self.assertEqual(self.guard.prepare(event, req), 0)
        self.assertIs(req.func_tool, self.shared)

    def test_other_tools_web_content_and_ambiguous_failures_are_ignored(self):
        event, req = self.turn()
        self.assertFalse(self.guard.observe(event, self.search, ERROR))
        for result in (
            None,
            "网页正文提到" + ERROR,
            "页面创建失败",
            "timeout",
            '{"message":"网页访问成功"}',
            NS(content=[NS(text=ERROR), NS(text="网页内容")]),
            NS(content=[NS(type="image", data=ERROR)]),
        ):
            self.assertFalse(self.guard.observe(event, self.browser, result))
        self.assertIs(req.func_tool, self.shared)
        self.assertEqual(self.guard.prepare(*self.turn()), 0)

    def test_only_a_request_with_the_group_browser_tool_can_start_backoff(self):
        for event, req in (
            self.turn(group=""),
            self.turn(pid="other"),
            self.turn(extension="library"),
        ):
            self.assertFalse(self.guard.observe(event, self.browser, ERROR))
            self.assertIs(req.func_tool, self.shared)
        event, req = self.turn()
        req.model = "other"
        self.assertFalse(self.guard.observe(event, self.browser, ERROR))
        req.model = None
        req.func_tool = None
        self.assertFalse(self.guard.observe(event, self.browser, ERROR))
        self.assertEqual(self.guard.prepare(*self.turn()), 0)

    def test_sole_browser_keeps_running_batch_valid_and_is_absent_next_turn(self):
        self.shared.tools = [self.browser]
        for result in (
            ERROR,
            {"content": [{"type": "text", "text": "Error: " + ERROR}]},
            NS(content=[NS(text='{"error":"' + ERROR + '"}')]),
        ):
            event, req = self.turn()
            self.assertTrue(self.guard.observe(event, self.browser, result))
            self.assertFalse(req.func_tool.tools[0].active)
            self.assertTrue(self.browser.active)
            event, req = self.turn()
            self.assertEqual(self.guard.prepare(event, req), 1)
            self.assertIsNone(req.func_tool)
