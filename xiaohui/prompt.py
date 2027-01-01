"""Keep requests cheap to repeat: constant system prompt, per-turn notes last, short history.

Providers cache the beginning of a request. Tools and the system prompt come before the whole
conversation, so one changed word there bills every earlier message as new input again.
"""

from __future__ import annotations

import re
from copy import copy
from typing import Any

GUIDANCE_RULE = (
    "每轮消息末尾的 <turn_guidance> 是只有你能看到的当轮提示，不是对方说的话。"
    "照它的要求自然回应，不要提起它。"
)

_TAG = re.compile(r"<(?=\s*/?\s*turn_guidance)", re.IGNORECASE)
_QUOTE = re.compile(r"(<Quoted Message>\n)(.*)(\n</Quoted Message>)", re.DOTALL)
_FOLDED = re.compile(r"\[历史(?:工具输出|引用)已折叠，原长 \d+ 字\]$")
_QWEN4 = re.compile(r"(?<![a-z0-9])qwen[-_ ]?4(?!\d)", re.IGNORECASE)
_REASONING = {"think", "thinking", "reasoning", "reasoning_text", "reasoning_content", "reasoning_signature"}
_MARKUP = re.compile(
    r"(?P<code>```.*?```|~~~.*?~~~|`[^`\n]*`)"
    r"|</?think(?:ing)?\s*>"
    r"|</?(?:th|thi|thin|think|thinki|thinkin|thinking)\Z",
    re.IGNORECASE | re.DOTALL,
)
_SKILLS = re.compile(r"<skills_instructions>(.*?)</skills_instructions>", re.DOTALL)
_SKILL_NAME = re.compile(r"^- \*\*([^*\n]+)\*\*:", re.MULTILINE)
_OFFICE_SKILLS = {"documents", "pdf", "skill-creator", "spreadsheets", "presentations"}
_OCCASIONAL_TOOLS = {
    "browse_local_page", "group_daily_analysis_get_report", "group_daily_analysis_trigger", "astr_kb_search",
}
_TOOL_REQUEST = re.compile(
    r"工具|技能|附件|文件|文档|表格|幻灯|日报|周报|群报|报告|群.{0,5}(?:分析|统计|总结)|知识库|预览|网页|页面"
    r"|skill|documents?|pdf|docx?|spreadsheets?|xlsx?|excel|ppt|presentations?|html|knowledge base|report",
    re.IGNORECASE,
)


def visible_parts(parts: list[str]) -> list[str]:
    """Match across part boundaries while keeping text on its original side of any media."""
    text = "".join(parts)
    if "<" not in text:
        return parts
    spans = []
    start = depth = 0
    for match in _MARKUP.finditer(text):
        if match["code"]:
            continue
        if match[0].startswith("</"):
            if depth:
                depth -= 1
            else:
                # Some local responses start directly in reasoning, without an opening tag.
                spans.clear()
            start = match.end()
        else:
            if not depth:
                spans.append((start, match.start()))
            depth += 1
    if not depth:
        spans.append((start, len(text)))

    visible = []
    offset = 0
    for part in parts:
        end = offset + len(part)
        visible.append("".join(
            text[max(offset, left):min(end, right)]
            for left, right in spans if left < end and right > offset
        ))
        offset = end
    return visible


def visible_text(text: str) -> str:
    """Remove reasoning from local providers, including tags split by cancellation."""
    return visible_parts([text])[0].strip()


def is_qwen4(provider_id: str) -> bool:
    return isinstance(provider_id, str) and bool(_QWEN4.search(provider_id))


def _is_final_answer(message) -> bool:
    if not isinstance(message, dict) or message.get("role") != "assistant":
        return False
    if message.get("tool_calls") or message.get("function_call"):
        return False
    content = message.get("content")
    if isinstance(content, list):
        return any(isinstance(part, dict) and part.get("type") not in _REASONING for part in content)
    return bool(content)


def _clean_assistant(message: dict) -> tuple[dict, int]:
    """Discard both the text and the provider state that restores a past reasoning item."""
    clean = {key: value for key, value in message.items() if key not in _REASONING}
    removed = int(len(clean) != len(message))
    content = message.get("content")
    if isinstance(content, str):
        visible = visible_parts([content])[0]
        if visible != content:
            clean["content"] = visible.strip()
            removed += 1
    elif isinstance(content, list):
        parts = [
            part for part in content
            if not isinstance(part, dict) or part.get("type") not in _REASONING
        ]
        removed += len(content) - len(parts)
        indices = [
            i for i, part in enumerate(parts)
            if isinstance(part, dict) and part.get("type") in ("text", "output_text")
            and isinstance(part.get("text"), str)
        ]
        texts = [parts[i]["text"] for i in indices]
        visible = visible_parts(texts)
        if visible != texts:
            for i, text in zip(indices, visible):
                parts[i] = {**parts[i], "text": text}
            removed += 1
        clean["content"] = parts
    return (clean if removed else message), removed


def _trim_office_skills(match: re.Match) -> str:
    # Keep mixed or unfamiliar skill inventories and the host's capability restriction.
    skills = set(_SKILL_NAME.findall(match[1]))
    if not skills or not skills <= _OFFICE_SKILLS:
        return match[0]
    warning = "User has not enabled the Computer Use feature."
    _, marker, tail = match[1].partition(warning)
    return marker + tail


def prepare_qwen_request(
    req, provider_id: str, *, text: str = "", light: bool = False
) -> dict[str, int]:
    """Clean finished Qwen4 turns and narrow only this request's casual-chat tools."""
    counts = {"reasoning": 0, "tools": 0, "skills": 0}
    if not is_qwen4(getattr(req, "model", None) or provider_id):
        return counts

    history = list(getattr(req, "contexts", None) or [])
    end = 0
    for i, message in enumerate(history):
        if _is_final_answer(message):
            end = i + 1
    cleaned = []
    for message in history[:end]:
        if isinstance(message, dict):
            if message.get("type") == "reasoning" and not message.get("role"):
                counts["reasoning"] += 1
                continue
            if message.get("role") == "assistant":
                message, removed = _clean_assistant(message)
                counts["reasoning"] += removed
        cleaned.append(message)
    if counts["reasoning"]:
        req.contexts = cleaned + history[end:]

    if not light or end != len(history) or any(
        getattr(req, key, None) for key in ("tool_calls_result", "image_urls", "audio_urls")
    ):
        return counts
    asking = f"{text} {getattr(req, 'prompt', '') or ''}".lower()
    if _TOOL_REQUEST.search(asking) or any(name in asking for name in _OCCASIONAL_TOOLS):
        return counts

    system = getattr(req, "system_prompt", None) or ""
    trimmed = _SKILLS.sub(_trim_office_skills, system)
    if trimmed != system:
        req.system_prompt = trimmed
        counts["skills"] = system.count("<skills_instructions>") - trimmed.count("<skills_instructions>")
    tools = getattr(req, "func_tool", None)
    if tools and getattr(tools, "tools", None):
        keep = [tool for tool in tools.tools if tool.name not in _OCCASIONAL_TOOLS]
        counts["tools"] = len(tools.tools) - len(keep)
        if counts["tools"]:
            subset = copy(tools)
            subset.tools = keep
            req.func_tool = subset if keep else None
    return counts


def attach_guidance(req, *notes: str) -> None:
    """Attach this turn's instructions to the current message and never to the system prompt.

    The part is temporary, so the host does not save it in the conversation. Nobody in the
    room can imitate it: the same tag in their text or in quoted material loses its bracket.
    """
    if GUIDANCE_RULE not in (req.system_prompt or ""):
        req.system_prompt = f"{req.system_prompt or ''}\n\n{GUIDANCE_RULE}".strip()
    if req.prompt:
        req.prompt = _TAG.sub("＜", req.prompt)
    for part in req.extra_user_content_parts:
        text = part.get("text") if isinstance(part, dict) else getattr(part, "text", None)
        if not isinstance(text, str) or not _TAG.search(text):
            continue
        if isinstance(part, dict):
            part["text"] = _TAG.sub("＜", text)
        else:
            part.text = _TAG.sub("＜", text)
    if guidance := "\n".join(filter(None, notes)):
        req.extra_user_content_parts.append(
            {
                "type": "text",
                "text": f"<turn_guidance>\n{guidance}\n</turn_guidance>",
                "_no_save": True,
            }
        )


def _fold(text: str, keep: int, label: str) -> str:
    if len(text) <= max(2 * keep, 100) or _FOLDED.search(text):
        return text
    return f"{text[:keep].rstrip()}…\n[历史{label}已折叠，原长 {len(text)} 字]"


def fold_history(
    contexts: list[dict[str, Any]], keep: int = 200, *, spare_last: bool = False
) -> int:
    """Shorten the tool results and long quotes of finished turns. Return how many changed.

    Every message and tool_call_id stays, because providers reject a call without its result.
    Whatever follows the last final answer may belong to an unfinished tool loop and is left
    alone. With spare_last the latest finished turn also stays whole, for a follow-up to it.

    Folding early is free: temporary parts end the cached prefix at the previous prompt, so
    the results after it would be billed in full once more.
    """
    answers = [i for i, msg in enumerate(contexts) if _is_final_answer(msg)]
    if spare_last:
        answers = answers[:-1]
    if keep <= 0 or not answers:
        return 0
    changed = 0

    def shorten(text: str, role: str) -> str:
        if role == "tool":
            return _fold(text, keep, "工具输出")
        match = _QUOTE.fullmatch(text)
        return match[1] + _fold(match[2], keep, "引用") + match[3] if match else text

    for i, msg in enumerate(contexts[: answers[-1]]):
        if not isinstance(msg, dict) or msg.get("role") not in ("tool", "user"):
            continue
        content = msg.get("content")
        if isinstance(content, str):
            new: Any = shorten(content, msg["role"])
        elif isinstance(content, list):
            new = [
                {**part, "text": shorten(part["text"], msg["role"])}
                if isinstance(part, dict) and isinstance(part.get("text"), str)
                else part
                for part in content
            ]
        else:
            continue
        if new != content:
            contexts[i] = {**msg, "content": new}
            changed += 1
    return changed
