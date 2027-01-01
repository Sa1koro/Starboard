"""Recover one rejected, non-streaming native group turn before AstrBot presents it."""

from __future__ import annotations

from copy import copy

from .prompt import is_qwen4, visible_text
from .trace import blame


def _field(item, name, default=None):
    return item.get(name, default) if isinstance(item, dict) else getattr(item, name, default)


def _single_provider(context, event, provider_id, req) -> bool:
    config = context.get_config(umo=event.unified_msg_origin)
    agent = config.get("agent", {})
    model = agent.get("config", {}).get("model", {})
    legacy = config.get("provider_settings", {})
    streaming = event.get_extra("enable_streaming", None)
    if streaming is None:
        streaming = legacy.get("streaming_response", True)
    selected = event.get_extra("selected_provider", None)
    name = getattr(req, "model", None) or event.get_extra("_agent_chat_model", None)
    return (
        streaming is False
        and agent.get("runtime", "astrbot") == "astrbot"
        and not model.get("fallback_provider_ids")
        and not legacy.get("fallback_chat_models")
        and (not selected or selected == provider_id)
        and is_qwen4(name or provider_id)
    )


def _retry_messages(messages, req, optional):
    """Keep every system instruction and the exact assembled user input, including quotes."""
    prompt = getattr(req, "prompt", None)
    if not messages or not prompt or not prompt.strip():
        return []
    current = messages[-1]
    if _field(current, "role") != "user" or _field(current, "_turn_continuation"):
        return []
    if getattr(req, "tool_calls_result", None) or any(
        getattr(req, key, None) for key in ("image_urls", "audio_urls")
    ):
        return []
    system = [m for m in messages[:-1] if _field(m, "role") in ("system", "developer")]
    system_prompt = getattr(req, "system_prompt", None)
    if system_prompt and not any(_field(m, "content") == system_prompt for m in system):
        return []

    content = _field(current, "content")
    kept = content
    if isinstance(content, list):
        if not content or _field(content[0], "text") != prompt:
            return []
        if any(_field(part, "type") != "text" for part in content):
            return []
        # Only our own temporary extras may be omitted. The prompt itself can look
        # identical to one of them, and other plugins also mark their parts temporary.
        kept = [content[0]]
        for part in content[1:]:
            if _field(part, "_no_save") and _field(part, "text") in optional:
                continue
            kept.append(part)
    elif content != prompt:
        return []
    if len(system) + 1 == len(messages) and kept == content:
        return []  # No optional context to remove. Replaying this request would do nothing.

    user = copy(current)
    if isinstance(user, dict):
        user["content"] = kept
    else:
        user.content = kept
    return [*system, user]


async def recover(context, event, run_context, response, provider_id, optional: tuple[str, ...]) -> str:
    """Called from on_agent_done, when an error has skipped on_llm_response.

    The native runner reads this response and its message list after the hook returns.
    A successful retry therefore uses the normal delivery and history path exactly once.
    """
    if (
        not event.get_group_id() or not is_qwen4(provider_id)
        or getattr(run_context, "run_end_reason", None) != "error"
        or getattr(response, "role", None) != "err"
    ):
        return ""
    detail = getattr(run_context, "run_error", "") or response.completion_text or ""
    reason = blame(RuntimeError(detail))
    if reason != "输入拦截":
        return "输出拦截" if reason == "输出拦截" else ""
    req = event.get_extra("_xh_recovery_request", None)
    if (
        not req or event.is_stopped() or event.get_extra("_xh_recovery_attempted", False)
        or event.get_extra("agent_stop_requested", False)
        or event.get_extra("action_type", None) == "live"
        or getattr(response, "is_chunk", False) or getattr(response, "tools_call_name", None)
    ):
        return reason
    try:
        if not _single_provider(context, event, provider_id, req):
            return reason
        messages = _retry_messages(run_context.messages, req, optional)
        if not messages:
            return reason
        event.set_extra("_xh_recovery_attempted", True)
        reply = await context.llm_generate(
            chat_provider_id=provider_id,
            model=getattr(req, "model", None),
            contexts=messages,
            tools=None,
            request_max_retries=1,
            persist=False,
        )
        if (
            event.is_stopped() or event.get_extra("agent_stop_requested", False)
            or getattr(reply, "role", "assistant") != "assistant"
            or getattr(reply, "tools_call_name", None) or getattr(reply, "is_chunk", False)
        ):
            return "重试失败"
        text = visible_text(reply.completion_text or "")
        if not text:
            return "重试失败"
        # The host uses Message instances. Minimal SDKs also accept plain dictionaries.
        final = type(messages[-1])(role="assistant", content=text)
    except Exception:  # Provider exceptions may include the entire input. Keep only a status.
        return "重试失败" if event.get_extra("_xh_recovery_attempted", False) else reason

    response.role = "assistant"
    response.result_chain = None
    response.completion_text = text
    response.reasoning_content = response.reasoning_signature = None
    for name in ("usage", "context_token_usage", "raw_completion", "id"):
        setattr(response, name, getattr(reply, name, None))
    run_context.messages.append(final)
    run_context.run_error = None
    run_context.run_end_reason = "completed"
    return "恢复成功"
