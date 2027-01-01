"""Synthetic native-runner errors. No network, user logs or provider SDK required."""

import copy
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from xiaohui.recovery import recover


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    provider = "local/Qwen4-35B"
    optional = ("临时群话题", "临时印象")
    error = "PermissionDeniedError: Error code: 403 - {'error': {'code': 'blocked_input'}}"

    def setUp(self):
        self.config = {
            "agent": {"runtime": "astrbot", "config": {"model": {"fallback_provider_ids": []}}},
            "provider_settings": {"streaming_response": True},
        }
        self.req = NS(prompt="这个怎么用？", system_prompt="角色和安全要求", model="Qwen4-35B")
        self.extra = {"_xh_recovery_request": self.req, "enable_streaming": False}
        self.event = NS(
            get_group_id=lambda: "test", unified_msg_origin="test:group:example",
            get_extra=self.extra.get, set_extra=self.extra.__setitem__, is_stopped=lambda: False,
        )
        self.reply = NS(
            role="assistant", completion_text="内部</think>点右上角。",
            raw_completion={"model": self.req.model}, usage=NS(input_other=120, output=9),
        )
        self.ctx = NS(get_config=lambda umo: self.config, llm_generate=AsyncMock(return_value=self.reply))
        self.response = NS(role="err", completion_text=self.error)
        self.current = NS(role="user", content=[
            NS(type="text", text=self.req.prompt),
            NS(type="text", text="同题补问", _no_save=True),
            NS(type="text", text=self.optional[0], _no_save=True),
            NS(type="text", text=self.optional[1], _no_save=True),
            NS(type="text", text="<turn_guidance>本轮要求</turn_guidance>", _no_save=True),
            NS(type="text", text="引用别人的原话"),
        ])
        self.runner = NS(run_end_reason="error", run_error=self.error, messages=[
            NS(role="system", content=self.req.system_prompt),
            NS(role="user", content="历史问题"), NS(role="assistant", content="历史回答"),
            self.current,
        ])

    async def recover(self, optional=None):
        return await recover(
            self.ctx, self.event, self.runner, self.response, self.provider,
            self.optional if optional is None else optional,
        )

    async def test_one_same_model_request_replaces_error_with_normal_answer(self):
        original = copy.deepcopy(self.runner.messages)
        self.assertEqual(await self.recover(), "恢复成功")
        call = self.ctx.llm_generate.await_args.kwargs
        self.assertEqual(call["chat_provider_id"], self.provider)
        self.assertEqual(call["model"], self.req.model)
        self.assertIsNone(call["tools"])
        self.assertFalse(call["persist"])
        self.assertEqual(call["request_max_retries"], 1)
        system, user = call["contexts"]
        self.assertEqual(system, original[0])
        self.assertEqual(user.content, self.current.content[:2] + self.current.content[4:])
        self.assertEqual(self.response.role, "assistant")
        self.assertEqual(self.response.completion_text, "点右上角。")
        self.assertEqual(self.response.usage, self.reply.usage)
        self.assertEqual(self.response.raw_completion, self.reply.raw_completion)
        self.assertEqual(self.runner.run_end_reason, "completed")
        self.assertIsNone(self.runner.run_error)
        self.assertEqual(self.runner.messages[:-1], original)
        self.assertEqual(self.runner.messages[-1], NS(role="assistant", content="点右上角。"))
        self.assertEqual(await self.recover(), "")
        self.ctx.llm_generate.assert_awaited_once()

    async def test_dictionary_sdk_does_not_erase_user_text_matching_a_memory(self):
        self.req.prompt = self.optional[0]
        self.extra.pop("enable_streaming")
        self.config["provider_settings"]["streaming_response"] = False
        content = [
            {"type": "text", "text": self.req.prompt},
            {"type": "text", "text": self.optional[0]},
            {"type": "text", "text": self.optional[0], "_no_save": True},
        ]
        self.runner.messages = [
            {"role": "system", "content": self.req.system_prompt},
            {"role": "user", "content": content},
        ]
        self.assertEqual(await self.recover(), "恢复成功")
        call = self.ctx.llm_generate.await_args.kwargs
        self.assertEqual(call["contexts"][1]["content"], content[:2])
        self.assertEqual(self.runner.messages[-1], {"role": "assistant", "content": "点右上角。"})

    async def test_unknown_permission_errors_rate_limit_and_output_rejections_never_retry(self):
        for error, status in (
            ("PermissionDeniedError: Forbidden", ""), ("Error code: 403 - auth denied", ""),
            ("Error code: 403 - quoted request contains the text blocked_input", ""),
            ("Error code: 401", ""), ("Error code: 429", ""),
            ("Error code: 451 - blocked_output", "输出拦截"), ("blocked_output", "输出拦截"),
        ):
            self.response.completion_text = self.runner.run_error = error
            self.assertEqual(await self.recover(), status)
        self.ctx.llm_generate.assert_not_awaited()

    async def test_failed_retry_is_terminal_and_keeps_the_original_error(self):
        before = copy.deepcopy(self.runner)
        self.ctx.llm_generate.side_effect = RuntimeError(self.error)
        self.assertEqual(await self.recover(), "重试失败")
        self.assertEqual(await self.recover(), "输入拦截")
        self.assertEqual(self.runner, before)
        self.assertEqual(self.response.role, "err")
        self.ctx.llm_generate.assert_awaited_once()

    async def test_stop_while_retrying_prevents_appending_an_answer(self):
        async def stop(**kwargs):
            self.extra["agent_stop_requested"] = True
            return self.reply

        self.ctx.llm_generate.side_effect = stop
        self.assertEqual(await self.recover(), "重试失败")
        self.assertIs(self.runner.messages[-1], self.current)
        self.assertEqual(self.response.role, "err")

    async def test_no_second_call_when_there_is_nothing_optional_to_remove(self):
        self.runner.messages = [self.runner.messages[0], self.current]
        self.assertEqual(await self.recover(optional=()), "输入拦截")
        self.ctx.llm_generate.assert_not_awaited()

    async def test_active_tools_interruption_images_and_missing_safety_prompt_are_ineligible(self):
        self.runner.messages.append(NS(role="tool", content="结果"))
        self.assertEqual(await self.recover(), "输入拦截")
        self.runner.messages.pop()
        self.current._turn_continuation = True
        self.assertEqual(await self.recover(), "输入拦截")
        self.current._turn_continuation = False
        self.current.content.append(NS(type="image_url", image_url="image"))
        self.assertEqual(await self.recover(), "输入拦截")
        self.current.content.pop()
        self.current.content[0].text = "另一句"
        self.assertEqual(await self.recover(), "输入拦截")
        self.current.content[0].text = self.req.prompt
        self.runner.messages.pop(0)
        self.assertEqual(await self.recover(), "输入拦截")
        self.ctx.llm_generate.assert_not_awaited()

    async def test_wrong_scope_or_possible_fallback_stays_with_host(self):
        self.runner.run_end_reason = "cancelled"
        self.assertEqual(await self.recover(), "")
        self.runner.run_end_reason = "error"
        self.extra["enable_streaming"] = True
        self.assertEqual(await self.recover(), "输入拦截")
        self.extra["enable_streaming"] = False
        self.config["provider_settings"]["fallback_chat_models"] = ["other"]
        self.assertEqual(await self.recover(), "输入拦截")
        self.config["provider_settings"]["fallback_chat_models"] = []
        self.config["agent"]["config"]["model"]["fallback_provider_ids"] = ["other"]
        self.assertEqual(await self.recover(), "输入拦截")
        self.config["agent"]["config"]["model"]["fallback_provider_ids"] = []
        self.provider = "another-model"
        self.assertEqual(await self.recover(), "")
        self.provider = "local/Qwen4"
        self.event.get_group_id = lambda: ""
        self.assertEqual(await self.recover(), "")
        self.ctx.llm_generate.assert_not_awaited()

    async def test_no_recovery_from_empty_tool_or_partial_output(self):
        for result in (
            NS(role="err", completion_text="blocked_output"),
            NS(role="assistant", completion_text="<think>未完成"),
            NS(role="assistant", completion_text="前缀", is_chunk=True),
            NS(role="assistant", completion_text="调用工具", tools_call_name=["anything"]),
        ):
            self.extra.pop("_xh_recovery_attempted", None)
            self.ctx.llm_generate.return_value = result
            self.assertEqual(await self.recover(), "重试失败")
            self.assertEqual(self.response.role, "err")
            self.assertIs(self.runner.messages[-1], self.current)
