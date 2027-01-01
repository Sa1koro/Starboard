"""Keep explicitly excluded messages out of optional background, never edit the question."""

from __future__ import annotations

import re
from collections import Counter

_PREFIX = re.compile(r"^(?:(?:⚠️?\s*)?\[DIRECTED AT YOU\]|\[At:\s*[^\]]*\]|群友\d+[：:]|\s)+", re.I)


def matches_held(value, held):
    raw = value.strip()
    plain = _PREFIX.sub("", raw)
    return raw in held or plain in held or any(len(text) >= 5 and text in raw for text in held)


class BackgroundGuard:
    def __init__(self, cfg):
        self.cfg = cfg
        self.held = {}

    def matches(self, text):
        words = self.cfg.get("memory_exclude_terms") or ()
        if not words or not text:
            return False
        if isinstance(words, str):
            words = words.splitlines()
        lower = text.casefold()
        return any(w.strip().casefold() in lower for w in words if isinstance(w, str) and w.strip())

    def refresh(self, memory, umo):
        # The native group reminder can still contain the original, even after isolation.
        with memory._connect() as db:
            rows = db.execute(
                "SELECT authored, content FROM group_messages WHERE umo=? AND summarized=2 "
                "ORDER BY id DESC LIMIT 200", (umo,)
            )
            self.held[umo] = frozenset(
                text.strip() for row in rows for text in row if text and text.strip()
            )

    def __call__(self, umo, text):
        if self.matches(text):
            return True
        return matches_held(text or "", self.held.get(umo, ()))


_SECTIONS = (
    ("群友印象", "印象"), ("近期群话题", "摘要"), ("共同经历", "经历"),
    ("较早群友", "早前发言"), ("最近群聊", "近期发言"), ("本群词义", "群词"),
    ("正在续聊", "续聊"),
)


def background_details(blocks):
    """Record only sizes and line counts of material that survived compaction."""
    counts, sizes = Counter(), Counter()
    for block in blocks:
        section = ""
        for line in block.splitlines():
            if line.startswith("【"):
                section = next((label for head, label in _SECTIONS if line.startswith("【" + head)), "")
                line = re.sub(r"^【[^】]+】", "", line).strip()
            if section and line.strip() and not line.startswith("<"):
                counts[section] += 1
                sizes[section] += len(line)
    return " · ".join(f"{key} {count} 行/{sizes[key]} 字" for key, count in counts.items())
