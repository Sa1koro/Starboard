"""Optional Starboard subject providers. No host dependency or implicit I/O."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Subject:
    text: str
    quote: str = ""
    caption: str = ""
    shared: str = ""
    mode: str = "casual"


class Capabilities:
    """Explicit opt-in enrichers only, called on an addressed request, never while listening."""

    def __init__(self):
        self._providers: dict[
            str, tuple[Callable[[Subject], bool], Callable[[Subject], Awaitable[str]]]
        ] = {}

    def register(self, name, matches, provide):
        if (
            name in self._providers
            or not name
            or not callable(matches)
            or not callable(provide)
        ):
            raise ValueError("Invalid or duplicate Starboard capability")
        self._providers[name] = (matches, provide)

    def remove(self, name):
        self._providers.pop(name, None)

    async def enrich(self, subject: Subject) -> list[str]:
        notes = []
        for name, (matches, provide) in tuple(self._providers.items()):
            try:
                if matches(subject):
                    result = await asyncio.wait_for(provide(subject), timeout=4)
                    if isinstance(result, str) and result.strip():
                        notes.append(f"[{name}] {result.strip()[:700]}")
            except Exception:  # Optional sources cannot break normal replies.
                continue
            if len(notes) >= 2:
                break
        return notes


def _card(data):
    for _ in range(2):
        if isinstance(data, str) and len(data) < 32000:
            try:
                data = json.loads(data)
            except ValueError:
                return ""
        if not isinstance(data, dict):
            return ""
        if "meta" in data or "data" not in data:
            break
        data = data["data"]
    if not isinstance(data, dict):
        return ""
    meta = data.get("meta")
    detail = (
        meta.get("detail_1") or meta.get("news") or meta.get("detail")
        if isinstance(meta, dict)
        else {}
    )
    parts = []
    for obj in (detail, data):
        if isinstance(obj, dict):
            for k in ("title", "desc", "prompt"):
                t = obj.get(k)
                if isinstance(t, str) and t.strip() and t not in parts:
                    parts.append(t)
    return " · ".join(parts)[:180]


def shared_content(chain):
    """Use only the attached card/forward preview. Don't fetch links or open other chats."""
    for comp in chain:
        name = type(comp).__name__
        if name == "Json":
            title = _card(getattr(comp, "data", None))
            if title:
                return "card", title
        if name == "Share":
            preview = " · ".join(
                v
                for v in (getattr(comp, "title", ""), getattr(comp, "content", ""))
                if isinstance(v, str) and v
            )
            return "card", preview[:180]
        if name in ("Nodes", "Node", "Forward"):
            nodes = getattr(comp, "nodes", None) or [comp]
            snippets = []
            for n in nodes[:4]:
                for p in (getattr(n, "content", None) or [])[:4]:
                    if type(p).__name__ == "Plain":
                        snippets.append(p.text[:60])
                    if type(p).__name__ == "Json":
                        snippets.append(_card(p.data))
            return "forward", " / ".join(snippets)[:180]
        if name == "Video":
            return "video", ""
    return "", ""
