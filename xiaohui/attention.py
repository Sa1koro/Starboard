"""Message salience and pacing. No AstrBot imports, clocks, I/O or model calls."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import pairwise
from statistics import median

# A single matching word is evidence, not an instruction to publish a reply.
ASK = (
    "有没有",
    "有谁",
    "谁来",
    "谁能",
    "求助",
    "怎么",
    "什么时候",
    "几点",
    "是啥",
    "啥时候",
    "哪些",
    "咋办",
    "咋弄",
    "如何",
    "为什么",
    "啥意思",
    "求推荐",
    "吃啥",
    "多少",
    "哪里",
    "哪款",
    "哪位",
    "哪个好",
    "什么原因",
    "有人吗",
    "有人在吗",
    "看不懂",
    "谁知道",
    "什么情况",
    "值不值",
    "求个",
    "能不能",
)
SHARE = (
    "分享",
    "离谱",
    "笑死我",
    "你们看",
    "居然",
    "第一次",
    "喜提",
    "终于",
    "居然能",
    "新买",
    "刚拍",
    "晒一下",
    "新闻",
    "刚官宣",
    "刚发布",
    "热搜",
    "快看",
    "大瓜",
    "破纪录",
)
JUNK = (
    "搬屎",
    "纯转发不讨论",
    "垃圾广告",
    "转发抽奖",
    "群发广告",
    "拼多多砍一刀",
    "转发领红包",
)
STICKER = ("卖萌", "可爱表情", "撒娇表情", "表情包", "纯表情", "表情贴纸", "贴图")
DETAIL = (
    "配文",
    "字幕",
    "上写",
    "底下写",
    "文字是",
    "吐槽",
    "反差",
    "谐音",
    "梗图",
    "对话",
    "截图",
    "台词",
)
TOPICAL = ("卡拉彼丘", "卡丘", "上号", "观星", "流星", "排位", "夜空", "冰淇淋", "星空")
LINK = re.compile(r"(?:https?://|www\.|b23\.tv/|BV[a-z0-9]{10})\S*", re.IGNORECASE)


def contains(text, words):
    return any(word in text for word in words)


def question(text: str) -> bool:
    return bool(text) and (
        contains(text, ASK)
        or text.endswith(("?", "？", "吗", "么", "嘛", "呢", "一起不"))
    )


def semantic_text(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def is_echo(reply: str, originals) -> bool:
    """Reject copy-pastes and near echoes; don't ban sharing short topic words."""
    new = semantic_text(reply)
    if not new:
        return True
    for raw in originals:
        old = semantic_text(raw[:240])
        if new == old or (len(new) >= 6 and new in old):
            return True
        if min(len(new), len(old)) >= 5:
            if SequenceMatcher(None, new, old, autojunk=False).ratio() >= 0.76:
                return True
            if len(old) >= 8 and old in new and len(new) - len(old) <= 5:
                return True
    return False


def distinct_threads(lines):
    recent = [line for line in lines if line.text and line.topic]
    counts = Counter(line.topic for line in recent)
    tags = tuple(
        label for label, n in counts.most_common(3) if n >= 2 and label != "心情"
    )
    pairs = [line for line in recent if line.topic in tags]
    if len(tags) < 2 or len({l.sender for l in pairs}) < 2:
        return ()
    return tags if sum(a.topic != b.topic for a, b in pairwise(pairs)) >= 3 else ()


@dataclass(frozen=True)
class Opportunity:
    kind: str
    score: float
    delay: int
    busy: bool
    threads: tuple[str, ...] = ()


@dataclass
class Attention:
    """Leaky attention bucket: a substantial unanswered share can skip the queue."""

    value: float = 0.0
    updated: float = -1e9
    last_view: float = -1e9

    def assess(
        self,
        now,
        history,
        *,
        kind,
        media="",
        care=False,
        can_bridge=True,
        view_rate=0.7,
        roll=0.5,
        supplement=False,
        reaction=False,
    ) -> Opportunity | None:
        if view_rate <= 0 or not history:
            return None
        target = history[-1]
        words = target.text.strip()
        body = " ".join((words, target.preview, *target.captions)).strip()
        bare_photo = media == "image" and not semantic_text(words)
        if not body or contains(body, JUNK) or not semantic_text(body):
            return None
        if media and semantic_text(body) in {
            "视频",
            "分享视频",
            "链接",
            "转发",
            "表情包",
            "聊天记录",
            "图片",
            "分享图片",
            "分享链接",
            "群聊的聊天记录",
        }:
            return None
        if (
            media == "image"
            and contains(body, STICKER)
            and not contains(body, DETAIL)
            and not question(words)
        ):
            return None
        recent = [l for l in history if 0 <= now - l.at <= 200]
        hot = [l for l in recent if now - l.at <= 35]
        busy = len(hot) >= 6 or (len(hot) >= 4 and len({l.sender for l in hot}) >= 3)
        gaps = [b.at - a.at for a, b in pairwise(recent[-10:]) if b.at > a.at]
        pace = min(30, max(2, median(gaps))) if gaps else 15
        threads = distinct_threads(recent[-8:]) if can_bridge else ()
        if kind not in threads or media or reaction or care:
            threads = ()
        ask = question(words) and not reaction
        personal = contains(words, TOPICAL)
        story = contains(words, SHARE)
        if bare_photo:
            # Allow time for a captioned photo's author to add a comment. At the
            # usual initiative an isolated screenshot rarely merits a draft.
            action, weight = "share", 0.42 if contains(body, DETAIL) else 0.34
        elif reaction:
            action, weight = "share", 0.54
        elif care:
            action, weight = "care", 0.91
        elif threads:
            action, weight = "bridge", 0.77
        elif ask and kind not in ("吃喝", "兴趣", "工作学习"):
            action, weight = "unanswered", 0.96
        elif media or story or supplement:
            action, weight = (
                "share",
                0.84 if (media or len(semantic_text(body)) >= 12) else 0.68,
            )
        elif kind in ("工作学习", "日常", "吃喝", "兴趣"):
            action, weight = "life", 0.86 if ask else 0.52
        elif kind in ("游戏", "其他游戏"):
            action, weight = "game", 0.47 if personal else 0.30
        elif len(semantic_text(body)) >= 9:
            action, weight = "fade", 0.23
        else:
            return None
        # A URL alone is not a claim that we have watched the video.
        if media == "link" and len(semantic_text(body.replace("[链接]", ""))) < 3:
            return None
        if media == "forward" and not (ask or story or personal):
            weight *= 0.54
        if personal and action != "game":
            weight += 0.12
        if supplement and not reaction:
            weight = max(0.84, weight)
        weight = min(1.0, weight)
        # Half-life is a conversation's cadence, not time since midnight. No
        # timer can fire on an empty room: each offer belongs to a new line.
        self.value *= 2 ** (-max(0.0, now - self.updated) / max(35.0, pace * 4))
        self.updated = now
        self.value = min(2.0, self.value + weight * (0.53 if busy else 1.0))
        threshold = 1.65 - 0.85 * view_rate
        urgency = weight >= 0.82 and (not busy or ask or story or personal)
        chance = (view_rate**2) * weight * (0.16 if busy else 0.75)
        watch_photo = bare_photo and not busy
        if not (urgency or watch_photo) and self.value < threshold and roll >= chance:
            return None
        if (
            busy
            and not urgency
            and not threads
            and (now - self.last_view < 18 or roll >= view_rate**2 * 0.18)
        ):
            return None
        if (
            action == "fade"
            and not supplement
            and (len(recent) < 4 or self.value < threshold)
        ):
            return None
        score = min(1.0, weight + 0.16 * max(0.0, self.value - weight))
        self.value = max(0.0, self.value - threshold)
        self.last_view = now
        # A quiet photo can stay cancellable while we wait for its author's words.
        if bare_photo:
            delay = math.ceil(max(24, min(60, pace * 3)))
        elif busy:
            delay = math.ceil(max(4, min(12, pace * 1.7)))
        elif action in ("share", "unanswered"):
            delay = math.ceil(max(8, min(28, pace * 1.3)))
        elif action == "bridge":
            delay = math.ceil(max(12, min(40, pace * 2)))
        else:
            delay = math.ceil(max(20, min(80, pace * 4)))
        if supplement:
            delay = min(delay, 14)
        return Opportunity(action, score, delay, busy, threads)
