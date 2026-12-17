"""Exercise both AstrBot API layouts without credentials or an installed bot."""

import importlib
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from xiaohui.retrieval import run_search

PLUGIN = "astrbot_plugin_xiaohui_core"
SEARCH = "astrbot_plugin_anysearch"


class CompatibilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict(sys.modules))
        for name in list(sys.modules):
            if name == "astrbot" or name.startswith("astrbot."):
                del sys.modules[name]
        for name in ("xiaohui.compat", "xiaohui.participation"):
            sys.modules.pop(name, None)
        for name in ("astrbot", "astrbot.core", "astrbot.core.star", "astrbot.api"):
            self.module(name).__path__ = []
        sys.modules["astrbot.api"].logger = Mock()
        self.module("astrbot.api.message_components")
        self.umo = "test:GroupMessage:abc"
        self.event = SimpleNamespace(
            unified_msg_origin=self.umo,
            get_group_id=lambda: "abc",
            plugins_name=None,
            is_stopped=lambda: False,
            get_result=lambda: None,
        )
        self.cfg = {
            "provider_settings": {"enable": True},
            "provider_ltm_settings": {
                "active_reply": {
                    "enable": True,
                    "method": "possibility_reply",
                    "possibility_reply": 0,
                    "whitelist": ["abc"],
                }
            },
        }
        self.context = SimpleNamespace(get_config=Mock(return_value=self.cfg))
        self.hooks = SimpleNamespace(on_tool_start=AsyncMock(), on_tool_end=AsyncMock())
        self.calls = []

        async def execute(tool, run_context, **args):
            self.calls.append((tool, run_context.context.event, args))
            yield SimpleNamespace(content=[SimpleNamespace(type="text", text="hit")])

        self.executor = SimpleNamespace(execute=execute)
        self.module(
            "astrbot.core.astr_agent_context",
            AstrAgentContext=SimpleNamespace,
            AgentContextWrapper=SimpleNamespace,
        )

    @staticmethod
    def module(name, **members):
        mod = ModuleType(name)
        vars(mod).update(members)
        sys.modules[name] = mod
        if "." in name:
            parent, attr = name.rsplit(".", 1)
            setattr(sys.modules[parent], attr, mod)
        return mod

    def modern(self):
        self.overrides = AsyncMock(return_value={})
        self.module("astrbot.core.session_overrides", get_overrides=self.overrides)
        self.module("astrbot.core.astr_agent_runtime").__path__ = []
        self.module(
            "astrbot.core.astr_agent_runtime.hooks", MainAgentHooks=lambda: self.hooks
        )
        self.module(
            "astrbot.core.astr_agent_runtime.tool_executor",
            FunctionToolExecutor=self.executor,
        )
        participation = importlib.import_module("xiaohui.participation")
        return participation.Participation(self.context, {"smart_participation": True})

    async def test_430_checks_effective_session_and_event(self):
        social = self.modern()
        self.assertTrue(await social.allowed(self.event))
        self.context.get_config.assert_called_with(umo=self.umo)
        self.overrides.assert_awaited_with(self.umo)
        for restriction in (
            {"plugin_set": []},
            {"plugin_set": [SEARCH]},
            {"disabled_plugins": [PLUGIN]},
            {"platform_settings": {"id_blacklist": ["abc"]}},
            {"platform_settings": {"id_blacklist": [self.umo]}},
            {"provider_settings": {"enable": False}},
        ):
            with (
                self.subTest(restriction=restriction),
                patch.dict(self.cfg, restriction),
            ):
                self.assertFalse(await social.allowed(self.event))
        self.event.plugins_name = [SEARCH]
        self.assertFalse(await social.allowed(self.event))

    async def test_430_later_restrictions_veto_pending_reply(self):
        social = self.modern()
        self.assertTrue(await social.allowed(self.event))
        for restriction in (
            {"provider_settings.enable": False},
            {"plugin_set": []},
            {"disabled_plugins": [PLUGIN]},
            {"platform_settings.id_blacklist": [self.umo]},
        ):
            self.overrides.return_value = restriction
            self.assertFalse(await social.allowed(self.event))
        self.overrides.side_effect = RuntimeError("unavailable")
        self.assertFalse(await social.allowed(self.event))

    async def check_tool(self):
        tool = SimpleNamespace(name="anysearch_search")
        self.assertEqual(await run_search(self.context, self.event, tool, "abc"), "hit")
        self.assertEqual(
            self.calls, [(tool, self.event, {"query": "abc", "max_results": 4})]
        )
        self.hooks.on_tool_start.assert_awaited_once()
        self.hooks.on_tool_end.assert_awaited_once()
        self.assertIs(
            self.hooks.on_tool_start.await_args.args[0].context.event, self.event
        )

    async def test_430_search_uses_runtime_hooks_and_respects_denial(self):
        self.modern()
        tool = SimpleNamespace(name="anysearch_search")
        await self.check_tool()
        self.overrides.return_value = {"disabled_plugins": [SEARCH]}
        self.assertFalse(await run_search(self.context, self.event, tool, "abc"))
        self.overrides.return_value = {}
        self.event.plugins_name = [PLUGIN]
        self.assertFalse(await run_search(self.context, self.event, tool, "abc"))
        self.assertEqual(len(self.calls), 1)
        self.hooks.on_tool_start.assert_awaited_once()

    async def test_429_uses_legacy_policy_and_executor(self):
        allow = AsyncMock(return_value=True)
        self.module(
            "astrbot.core.star.session_llm_manager",
            SessionServiceManager=SimpleNamespace(
                is_session_enabled=allow, is_llm_enabled_for_session=allow
            ),
        )
        plugin_enabled = AsyncMock(return_value=True)
        self.module(
            "astrbot.core.star.session_plugin_manager",
            SessionPluginManager=SimpleNamespace(
                is_plugin_enabled_for_session=plugin_enabled
            ),
        )
        self.module("astrbot.core.astr_agent_hooks", MAIN_AGENT_HOOKS=self.hooks)
        self.module(
            "astrbot.core.astr_agent_tool_exec", FunctionToolExecutor=self.executor
        )
        await self.check_tool()
        plugin_enabled.assert_awaited_with(self.umo, SEARCH)
        plugin_enabled.return_value = False
        tool = SimpleNamespace(name="anysearch_search")
        self.assertFalse(await run_search(self.context, self.event, tool, "abc"))
        self.assertEqual(len(self.calls), 1)

    async def test_each_source_obeys_its_own_plugin_switch(self):
        self.modern()
        bing = SimpleNamespace(
            name="web_search_bing",
            handler_module_path="data.plugins.astrbot_plugin_bing_search.main",
        )
        other = SimpleNamespace(
            name="web_search_custom",
            handler_module_path="data.plugins.custom.tools.web",
        )
        native = SimpleNamespace(name="web_search_tavily", handler_module_path=None)
        self.context.get_all_stars = lambda: [
            SimpleNamespace(name=name, module_path=f"data.plugins.{name}.main")
            for name in ("astrbot_plugin_bing_search", "custom")
        ]
        for tool, args in (
            (bing, {"query": "abc", "count": 8}),
            (native, {"query": "abc", "max_results": 5}),
            (other, {"query": "abc"}),
        ):
            self.assertEqual(
                await run_search(self.context, self.event, tool, "abc"), "hit"
            )
            self.assertEqual(self.calls[-1], (tool, self.event, args))
        self.overrides.return_value = {
            "disabled_plugins": ["astrbot_plugin_bing_search", "custom"]
        }
        self.assertFalse(await run_search(self.context, self.event, bing, "abc"))
        self.assertFalse(await run_search(self.context, self.event, other, "abc"))
        self.assertTrue(await run_search(self.context, self.event, native, "abc"))
        self.overrides.return_value = {}
        unknown = SimpleNamespace(
            name="web_search_x", handler_module_path="data.plugins.x.main"
        )
        self.assertFalse(await run_search(self.context, self.event, unknown, "abc"))
        self.assertEqual(len(self.calls), 4)
