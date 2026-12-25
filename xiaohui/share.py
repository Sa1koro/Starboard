"""Keep a picture, its author's words and selected background together."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .followup import shared_words
from .memory import _description
from .social import CHANGE, SENSITIVE, Line


def overlaps(text, subject):
    common = {"截图", "图片", "画面", "群友", "分享", "游戏", "表示", "显示", "今天", "一个"}
    return bool(shared_words(text, subject) - common)


@dataclass
class PictureShare:
    photo: Line
    history: list[Line]
    later: list[Line] = field(default_factory=list)
    background: list[str] = field(default_factory=list)

    def add(self, line):
        if not line.visible or line.noise or line.reference or line.text.startswith(CHANGE):
            return
        if not 0 <= line.at - self.photo.at <= 60:
            return
        if line.captions and not line.follows_image(self.photo):
            return
        if line.sender != self.photo.sender and not overlaps(line.text, self.photo.content):
            return
        self.later.append(line)
        del self.later[:-6]

    def subject(self):
        lead = [line.text for line in self.history if line.sender == self.photo.sender]
        return " ".join([*lead[-3:], self.photo.content, *(line.content for line in self.later)])

    def recall(self, store, umo):
        """Consider only same-group facts about the sender and matching digest sentences."""
        subject = self.subject()
        notes, digests = store.picture_memories(umo, self.photo.sender)
        facts = []
        for fact in notes:
            if _description(fact, 100) and not SENSITIVE.search(fact) and overlaps(fact, subject):
                facts.append(fact)
        context = ["发图者相关印象：" + "；".join(facts[:2])] if facts else []
        for digest in digests:
            for sentence in re.split(r"[。！？；\n]", digest):
                if _description(sentence, 110) and not SENSITIVE.search(sentence) and overlaps(sentence, subject):
                    return [*context, "本群较早的话题：" + sentence]
        return context

    def render(self, related=None, view="", *, judging=False):
        # Keep the speaker labels stable when the planner selects a subset.
        speakers = [self.photo.sender]
        parts = []
        subject = self.subject()
        for number, line in enumerate(self.history, 1):
            if line.sender not in speakers:
                speakers.append(line.sender)
            if not judging:
                if related is not None:
                    if number not in related:
                        continue
                elif not (line.sender == self.photo.sender or overlaps(line.content, subject)):
                    continue
            parts.append(f"[{number}] " + line.render(speakers.index(line.sender) + 1))
        sections = []
        if self.background:
            sections.append("【相关记忆，仅供理解】\n" + "\n".join(self.background))
        if parts:
            sections.append("【发图前的群聊】\n" + "\n".join(parts if judging else parts[-8:]))
        sections.append("【当前分享，群友1发图】\n" + self.photo.render(1))
        for line in self.later:
            label = "发图者补充" if line.sender == self.photo.sender else "其他群友接话"
            sections.append(label + "：" + line.content)
        if view == "opponent":
            sections.append("【视角】图中是对手一方的结果，群友1在另一方。对手胜利时，群友1这局输了。")
        elif view == "other":
            sections.append("【视角】群友1转发别人的图。图中经历属于别人。")
        return "\n".join(sections)
