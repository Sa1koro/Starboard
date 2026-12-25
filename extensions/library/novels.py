"""茵蒂克丝 · 魔法禁书目录. A read-only in-memory index of local fan fiction."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

_BREAK = re.compile(r"^[—=*＊_#-]{3,}|^第[一二三四五六七八九十百\d]+[章节幕]")
_NOTE = re.compile(r"^(?:作者有话说|写在前面|前言|题外话|后记|感谢阅读|https?://|[Pp][Ss][：:])")


def _passages(text: str) -> Iterator[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    opening = "".join(lines[:5])
    if "题主" in opening and "论证" in text:
        return  # Commentary about a character, not dialogue or narrative.
    if "叠个盾" in opening or "创作声明" in opening:
        for i, line in enumerate(lines):
            if line.startswith(("故事", "正文", "第一章")):
                lines = lines[i:]
                break
    block = ""
    for line in lines:
        skip = _BREAK.match(line) or _NOTE.match(line)
        if block and (skip or len(block) + len(line) >= 520):
            yield block
            block = ""
        if skip or line in {"正文", "完", "全文完", "END"}:
            continue
        while len(line) > 520:
            end = max(line.rfind(mark, 0, 519) for mark in "。！？；”）」")
            cut = end + 1 if end >= 240 else 520
            yield line[:cut]
            line = line[cut:]
        block = f"{block}\n{line}" if block else line
    if block:
        yield block


def _terms(text: str) -> set[str]:
    return {
        word[i : i + size]
        for word in re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+", text.lower())
        for size in (2, 3)
        for i in range(len(word) - size + 1)
    }


class NovelIndex:
    def __init__(self):
        self.books = 0
        self.skipped = 0
        self.passages: list[str] = []
        self.postings: dict[str, list[int]] = defaultdict(list)
        self.dialogue: set[int] = set()

    @classmethod
    def from_directory(cls, folder: Path, uploads: Iterable[Path] = ()) -> NovelIndex:
        index = cls()
        seen = set()
        for path in sorted(set(folder.glob("*.txt")).union(uploads)):
            if not path.is_file() or path.is_symlink():
                continue
            try:
                data = path.read_bytes()
                try:
                    text = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = data.decode("gb18030")
            except (OSError, UnicodeError):
                index.skipped += 1
                continue
            before = len(index.passages)
            for passage in _passages(text):
                if len(passage) < 30 or passage in seen:
                    continue
                seen.add(passage)
                number = len(index.passages)
                index.passages.append(passage)
                if "星绘" in passage and any(mark in passage for mark in "“「『\""):
                    index.dialogue.add(number)
                for term in _terms(passage):
                    index.postings[term].append(number)
            if len(index.passages) > before:
                index.books += 1
            else:
                index.skipped += 1
        return index

    def _scores(self, query: str) -> Counter:
        scores = Counter()
        for term in sorted(_terms(query) - {"你好", "好的", "好吧", "好呀", "谢谢"}):
            matches = self.postings.get(term)
            if matches:
                weight = math.log1p(len(self.passages) / len(matches))
                for number in matches:
                    scores[number] += weight
        return scores

    def references(self, opening: str, turn: str) -> str:
        """Keep one voice for the scene. Refresh the setting with the player's turn."""
        if not self.passages:
            return ""
        scores = self._scores(opening)
        if not self.dialogue.intersection(scores):
            scores.update(self._scores("星绘 前辈 星庇所"))
        choices = self.dialogue or range(len(self.passages))
        voice = max(choices, key=lambda n: (scores[n], -n))
        excerpts = ["【文风样本】\n" + self.passages[voice]]
        for number, score in self._scores(turn).most_common():
            if number != voice and score >= 2:
                excerpts.append("【相似情境】\n" + self.passages[number])
                break
        return "\n\n".join(excerpts)
