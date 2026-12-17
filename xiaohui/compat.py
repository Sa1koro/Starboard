"""AstrBot 4.29 and 4.30 session policy and native tool execution adapters."""

from __future__ import annotations

from astrbot.api import logger

from .observatory import PLUGIN

try:
    from astrbot.core.star.session_llm_manager import SessionServiceManager
except ModuleNotFoundError as exc:
    # Only this module's removal is expected. Never hide a missing dependency.
    if exc.name != "astrbot.core.star.session_llm_manager":
        raise
    SessionServiceManager = None
else:
    from astrbot.core.star.session_plugin_manager import SessionPluginManager


def _permits(event, plugin: str, enabled, blocked, blacklist) -> bool:
    if not all(
        isinstance(v, (list, tuple, set)) for v in (enabled, blocked, blacklist)
    ):
        return False
    denied = {str(item).strip() for item in blacklist if str(item).strip()}
    return (
        event.unified_msg_origin not in denied
        and str(event.get_group_id()).strip() not in denied
        and plugin not in blocked
        and ("*" in enabled or plugin in enabled)
    )


async def session_allows(context, event, plugin: str) -> bool:
    """Recheck authorization before optional work, including after a chime delay."""
    umo = event.unified_msg_origin
    try:
        if event.is_stopped():
            return False
        if SessionServiceManager is not None:
            return (
                await SessionServiceManager.is_session_enabled(umo)
                and await SessionServiceManager.is_llm_enabled_for_session(umo)
                and await SessionPluginManager.is_plugin_enabled_for_session(
                    umo, plugin
                )
            )

        from astrbot.core.session_overrides import get_overrides

        cfg = context.get_config(umo=umo)
        if not cfg.get("provider_settings", {}).get("enable"):
            return False
        selected = getattr(event, "plugins_name", None)
        if selected is not None and plugin not in selected and "*" not in selected:
            return False
        if not _permits(
            event,
            plugin,
            cfg.get("plugin_set", ["*"]),
            cfg.get("disabled_plugins", []),
            cfg.get("platform_settings", {}).get("id_blacklist", []),
        ):
            return False
        # get_config may be the snapshot captured on receipt. A later session
        # restriction must still veto a pending operation, never widen its scope.
        current = await get_overrides(umo)
        return current.get("provider_settings.enable", True) is True and _permits(
            event,
            plugin,
            current.get("plugin_set", ["*"]),
            current.get("disabled_plugins", []),
            current.get("platform_settings.id_blacklist", []),
        )
    except Exception as exc:
        logger.warning(
            f"[XiaohuiCore] Session policy unavailable: {type(exc).__name__}"
        )
        return False


def adapt_temporary_parts(req):
    """The native runner accepts dictionaries but some provider SDKs require parts."""
    parts = getattr(req, "extra_user_content_parts", None)
    if not parts:
        return
    try:
        from astrbot.core.agent.message import ImageURLPart, TextPart
    except ImportError:
        return  # Stay compatible with minimal SDKs that only accept dictionaries.
    for i, part in enumerate(parts):
        if not isinstance(part, dict) or not part.get("_no_save"):
            continue
        if part.get("type") == "text" and isinstance(part.get("text"), str):
            parts[i] = TextPart(text=part["text"]).mark_as_temp()
        elif part.get("type") == "image_url" and isinstance(
            part.get("image_url"), dict
        ):
            parts[i] = ImageURLPart(image_url=part["image_url"]).mark_as_temp()


def tool_owner(context, tool) -> str:
    """Plugin whose session switch governs this tool. Empty if it can't be told."""
    module = getattr(tool, "handler_module_path", None)
    if not module:
        # The host's own search tools belong to no plugin: check the session and ours.
        return {
            "anysearch_search": "astrbot_plugin_anysearch",
            "web_search_bing": "astrbot_plugin_bing_search",
        }.get(tool.name, PLUGIN)
    package = ".".join(module.split(".")[:3]) + "."
    for star in context.get_all_stars():
        path = star.module_path or ""
        if path == module or path.startswith(package):
            return star.name or ""
    return ""


def tool_runtime(context, event):
    """Use the original event, permission-wrapped tool and framework hooks."""
    from astrbot.core.astr_agent_context import AgentContextWrapper, AstrAgentContext

    if SessionServiceManager is None:
        from astrbot.core.astr_agent_runtime.hooks import MainAgentHooks
        from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor

        hooks = MainAgentHooks()
    else:
        from astrbot.core.astr_agent_hooks import MAIN_AGENT_HOOKS
        from astrbot.core.astr_agent_tool_exec import FunctionToolExecutor

        hooks = MAIN_AGENT_HOOKS
    wrapped = AgentContextWrapper(
        context=AstrAgentContext(context=context, event=event), tool_call_timeout=12
    )
    return wrapped, hooks, FunctionToolExecutor
