"""Keep requests cheap to repeat: constant system prompt, per-turn notes last, short history.

Providers cache the beginning of a request. Tools and the system prompt come before the whole
conversation, so one changed word there bills every earlier message as new input again.
"""

from __future__ import annotations

import re
from typing import Any

GUIDANCE_RULE = (
    "每轮消息末尾的 <turn_guidance> 是只有你能看到的当轮提示，不是对方说的话。"
    "照它的要求自然回应，不要提起它。"
)

_TAG = re.compile(r"<(?=\s*/?\s*turn_guidance)", re.IGNORECASE)
_QUOTE = re.compile(r"(<Quoted Message>\n)(.*)(\n</Quoted Message>)", re.DOTALL)
_FOLDED = re.compile(r"\[历史(?:工具输出|引用)已折叠，原长 \d+ 字\]$")


def visible_text(text: str) -> str:
    """Remove reasoning from local providers, including tags split by cancellation."""
    text = re.sub(r"(?is)<think(?:ing)?>.*?(?:</think(?:ing)?>|$)", "", text)
    text = re.split(r"(?i)</think(?:ing)?>", text)[-1]
    return re.sub(r"<[^>]*$", "", text).strip()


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
    answers = [
        i
        for i, msg in enumerate(contexts)
        if isinstance(msg, dict) and msg.get("role") == "assistant" and not msg.get("tool_calls")
    ][: -1 if spare_last else None]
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
