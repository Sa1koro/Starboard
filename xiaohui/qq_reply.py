"""Lay out a complete QQ answer without splitting links, literal code or quotes."""

from __future__ import annotations

import asyncio
import re

import astrbot.api.message_components as Comp
from astrbot.api import logger

from .router import MODE_CASUAL

_FENCE = re.compile(r"^\s*(```|~~~)")
_RULE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?\s*$")
_BULLET = re.compile(r"^\s*[-*+]\s+")
_INLINE = re.compile(r"`([^`]+)`|\[([^\]]+)\]\((https?://[^\s]+?)\)|\*\*(.+?)\*\*")


def _inline(match):
    code, label, url, bold = match.groups()
    if url:
        return f"{label}（{url}）" if url != label else url
    return code or bold


def plain_qq(text):
    """Forward nodes also contain plain text. Keep the contents of fences verbatim."""
    lines = []
    fence = ""
    structured = False
    for line in text.splitlines():
        marker = _FENCE.match(line)
        if fence:
            if marker and marker[1] == fence:
                fence = ""
            else:
                lines.append(line)
        elif marker:
            if marker[1] in line[marker.end():]:
                lines.append(line.replace(marker[1], "", 2))
            else:
                fence = marker[1]
            structured = True
        elif _RULE.fullmatch(line):
            structured = True
        else:
            line = _INLINE.sub(_inline, line)
            line = re.sub(r"^\s*#{1,6}\s+(.+)$", r"【\1】", line)
            line = _BULLET.sub("• ", line)
            line = re.sub(r"^>\s+", "引用　", line)
            if line.strip().startswith("|") and line.strip().endswith("|"):
                line = "　".join(cell.strip() for cell in line.strip()[1:-1].split("|"))
            lines.append(line)
    return "\n".join(lines).strip("\n") or text, structured


def two_parts(text):
    """Prefer a paragraph break, then a complete sentence close to the middle."""
    if len(text) < 60:
        return None
    for pattern in (r"\n+", r"[。！？!?…]+[”’」』）]*"):
        cuts = []
        for match in re.finditer(pattern, text):
            cut = match.end()
            first = text[:cut].rstrip()
            if len(first) < 16 or len(text[cut:].lstrip()) < 16:
                continue
            if any(first.count(a) != first.count(b) for a, b in ("“”", "「」", "『』", "（）")):
                continue
            cuts.append(cut)
        if cuts:
            cut = min(cuts, key=lambda i: abs(2 * i - len(text)))
            return text[:cut].rstrip(), text[cut:].lstrip()
    return None


def decorate(event, result, mode, config):
    if (
        not result.is_llm_result()
        or getattr(result, "type", None) in ("tool_call", "tool_call_result", "reasoning", "chatui_error", "agent_stats")
        or not all(isinstance(c, Comp.Plain) for c in result.chain)
        or config.get("provider_tts_settings", {}).get("enable")
        or config.get("t2i") or getattr(result, "use_t2i_", False)
        or event.get_extra("_xh_qq_layout", "")
    ):
        return
    raw = "".join(c.text for c in result.chain).strip()
    if not raw:
        return
    text, structured = plain_qq(raw)
    platform = config.get("platform_settings", {})
    batch = event.get_extra("_xh_question_batch", None)
    joint = batch and batch.accepted.is_set()
    casual = mode == MODE_CASUAL and not joint
    limit = 300 if casual else 180
    if structured or len(text) >= limit or len(text) > platform.get("forward_threshold", 1500):
        result.chain = [Comp.Node(
            uin=str(event.get_self_id()), name="小绘精灵", content=[Comp.Plain(text=text)]
        )]
        event.set_extra("_xh_qq_layout", "合并转发")
        return
    native_split = platform.get("segmented_reply", {}).get("enable")
    if casual and not native_split and not re.search(r"https?://|`", raw):
        parts = two_parts(text)
        if parts:
            text, tail = parts
            event.set_extra("_xh_qq_tail", (text, tail))
    result.chain = [Comp.Plain(text=text)]
    event.set_extra("_xh_qq_layout", "文本")


async def finish_reply(event):
    """Send a second bubble only after the quoted first bubble actually went out."""
    pending = event.get_extra("_xh_qq_tail", None)
    if not pending:
        return
    event.set_extra("_xh_qq_tail", None)
    first, tail = pending
    result = event.get_result()
    if not result or not result.chain or not any(
        isinstance(c, Comp.Plain) and c.text.rstrip().endswith(first) for c in result.chain
    ):
        return
    await asyncio.sleep(min(1.6, 0.6 + len(tail) / 100))
    if event.is_stopped() or event.get_extra("agent_stop_requested", False):
        return
    try:
        await event.send(event.plain_result(tail))
    except Exception as exc:
        logger.warning(f"[XiaohuiCore] Second QQ message failed: {type(exc).__name__}")
        event.set_extra("_xh_qq_layout", "仅发出第一段")
        return
    event.set_extra("_xh_qq_layout", "分两条")
    return first + "\n" + tail
