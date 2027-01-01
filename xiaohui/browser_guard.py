"""Request-local backoff for a full browse_web session pool."""

from __future__ import annotations

import json
import re
import time
from copy import copy

from .prompt import is_qwen4

_FULL = re.compile(
    r"(?:❌\s*)?(?:(?:error|错误|浏览器错误)\s*[:：]\s*)?"
    r"会话数已达上限或页面创建失败[。.!！]?",
    re.IGNORECASE,
)


def _exhausted(result) -> bool:
    # AstrBot passes an MCP CallToolResult. Some adapters return a bare
    # message or serialize the tool's error object into a single text part.
    content = (
        result.get("content", result)
        if isinstance(result, dict)
        else getattr(result, "content", result)
    )
    if isinstance(content, (list, tuple)):
        if len(content) != 1:
            return False
        block = content[0]
        content = (
            block.get("text")
            if isinstance(block, dict)
            else getattr(block, "text", None)
        )
    if (
        isinstance(content, str)
        and len(content) <= 512
        and content.lstrip().startswith("{")
    ):
        try:
            content = json.loads(content)
        except ValueError:
            return False
    if isinstance(content, dict):
        content = content.get("error")
    return isinstance(content, str) and bool(_FULL.fullmatch(content.strip()))


def _scope(event, req):
    provider = event.get_extra("_xh_provider", "")
    if (
        not req
        or not event.get_group_id()
        or event.get_extra("_xh_extension", None)
        or not is_qwen4(provider)
        or not is_qwen4(getattr(req, "model", None) or provider)
    ):
        return None
    return event.unified_msg_origin, provider


def _exclude_browser(req, *, running=False) -> int:
    tools = getattr(req, "func_tool", None)
    current = getattr(tools, "tools", None) or ()
    keep = [tool for tool in current if tool.name != "browse_web"]
    removed = len(current) - len(keep)
    if not removed:
        return 0
    subset = copy(tools)
    if running and not keep:
        # The native runner exits a batch early on an empty ToolSet, losing
        # earlier tool_call_ids. Preserve a local inactive entry for this batch.
        inactive = copy(current[0])
        inactive.active = False
        keep.append(inactive)
    subset.tools = keep
    req.func_tool = subset if keep else None
    return removed


class BrowserGuard:
    def __init__(self):
        self._until: dict[tuple[str, str], float] = {}

    def prepare(self, event, req) -> int:
        scope = _scope(event, req)
        if scope not in self._until:
            return 0
        if time.monotonic() >= self._until[scope]:
            del self._until[scope]
            return 0
        return _exclude_browser(req)

    def observe(self, event, tool, tool_result) -> bool:
        """Called by on_llm_tool_respond after the native runner reads a result."""
        if getattr(tool, "name", None) != "browse_web" or not _exhausted(tool_result):
            return False
        req = event.get_extra("_xh_recovery_request", None)
        scope = _scope(event, req)
        if not scope or not _exclude_browser(req, running=True):
            return False
        now = time.monotonic()
        self._until = {key: end for key, end in self._until.items() if end > now}
        self._until[scope] = now + 60
        return True
