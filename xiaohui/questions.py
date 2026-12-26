"""Collect related, explicit QQ questions before AstrBot starts a normal turn."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field

import astrbot.api.message_components as Comp

from .attention import is_echo, semantic_text
from .followup import shared_words
from .social import CHANGE, SENSITIVE, topic

_FILLER = re.compile(
    r"小绘(?:精灵)?|星绘|请问|麻烦|能不能|可不可以|帮我|你觉得|你怎么看|我想知道|说一下|解释一下|"
    r"为什么|是什么|是不是|怎么样|怎么|如何|哪个|什么|多少|这个|那个|一下|细说"
)
_PERSONAL = re.compile(r"^(?:那|所以)?(?:我呢|我的呢|我也|换我呢|你觉得我)|提醒我|发给|帮我发|定时|执行命令")
_ACCEPT_TIMEOUT = 6


@dataclass(eq=False)
class Question:
    sender: str
    name: str
    text: str
    quote_id: str
    admin: bool

    @classmethod
    def read(cls, event):
        if (
            not event.is_at_or_wake_command
            or getattr(event, "call_llm", False)
            or event.get_extra("handlers_parsed_params", {})
            or event.get_extra("provider_request", None)
        ):
            return None
        bot = str(event.get_self_id())
        quote_id = ""
        parts = []
        addressed = False
        for item in event.get_messages():
            if isinstance(item, Comp.Plain):
                parts.append(item.text)
            elif isinstance(item, Comp.At) and str(item.qq) == bot:
                addressed = True
            elif isinstance(item, Comp.Reply) and str(item.sender_id) == bot:
                # OneBot may retain a nested reply and a mention in the bot's own quote.
                if any(
                    not isinstance(c, (Comp.Plain, Comp.At, Comp.Reply))
                    for c in (getattr(item, "chain", None) or [])
                ):
                    return None
                quote_id = str(item.id or "")
                addressed = True
            else:
                return None  # Media, commands and messages to another person need their own turn.
        text = " ".join(parts).strip()
        if not addressed or not 1 <= len(text) <= 400 or text.startswith(("/", *CHANGE)):
            return None
        if SENSITIVE.search(text) or _PERSONAL.search(text):
            return None
        name = " ".join((event.get_sender_name() or "").split())[:32]
        if not name or SENSITIVE.search(name):
            name = "群友"
        return cls(str(event.get_sender_id()), name, text, quote_id, getattr(event, "role", "") == "admin")

    def related(self, other: Question) -> bool:
        if self.quote_id and other.quote_id and self.quote_id != other.quote_id:
            return False
        if self.sender == other.sender and semantic_text(self.text) == semantic_text(other.text):
            return True
        first = _FILLER.sub(" ", self.text)
        second = _FILLER.sub(" ", other.text)
        shared = shared_words(first, second) - {"今天", "现在", "一个", "可以", "是吗"}
        if self.quote_id and self.quote_id == other.quote_id:
            left, right = topic(first), topic(second)
            return bool(shared) or left == right
        if self.sender == other.sender and other.text.startswith(("补充", "我是说", "我指的是", "还有呢")):
            return True
        if not shared:
            return False
        # A broad category ("技术") or generic question wording is too weak on its own.
        return (
            len(shared) >= 2
            or any(word.isascii() and len(word) >= 3 for word in shared)
            or is_echo(first, [second])
            or min(len(semantic_text(first)), len(semantic_text(second))) <= 3
        )


@dataclass(eq=False)
class Batch:
    questions: list[Question] = field(default_factory=list)
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    accepted: asyncio.Event = field(default_factory=asyncio.Event)
    lead: Question | None = None
    review_id: int | None = None

    def accept(self, req, review_id):
        """Only suppress the other wakes once a real model request owns their input."""
        if len(self.questions) < 2:
            return ""
        speakers = {}
        lines = []
        for q in self.questions:
            number = speakers.setdefault(q.sender, len(speakers) + 1)
            lines.append(f"群友{number}（{q.name}）：{q.text}")
        req.extra_user_content_parts.append({
            "type": "text",
            "text": "【这一轮的同题提问，含当前这句】\n" + "\n".join(lines),
            "_no_save": True,
        })
        self.review_id = review_id
        self.accepted.set()
        return "\n".join(q.text for q in self.questions if q is not self.lead)


class QuestionWindows:
    def __init__(self):
        self.pending = {}

    def close(self):
        for batches in self.pending.values():
            for batch, timer in batches.items():
                timer.cancel()
                batch.ready.set()
        self.pending.clear()

    def _seal(self, key, batch):
        batches = self.pending[key]
        del batches[batch]
        if not batches:
            del self.pending[key]
        if len(batch.questions) > 1:
            # A member's input must never execute under an admin's tool permissions.
            batch.lead = min(batch.questions, key=lambda q: (q.admin, not q.quote_id))
        batch.ready.set()

    async def collect(self, event, seconds):
        question = Question.read(event)
        if not question:
            return None
        key = (
            event.unified_msg_origin, str(event.get_self_id()),
            event.get_extra("selected_provider", None), tuple(getattr(event, "plugins_name", None) or ()),
        )
        batches = self.pending.setdefault(key, {})
        batch = next((
            b for b in batches if b.questions and len(b.questions) < 6
            and b.questions[0].related(question)
        ), None)
        if batch is None:
            batch = Batch()
            # A fixed deadline from the first question. Traffic cannot extend it.
            batches[batch] = asyncio.get_running_loop().call_later(seconds, self._seal, key, batch)
        batch.questions.append(question)
        try:
            await batch.ready.wait()
            if not batch.lead:
                return None
            if batch.lead is question:
                event.set_extra("_xh_question_batch", batch)
                return None
            # Core can steer a prior turn or another plugin can consume the lead.
            # In either case there may be no on_llm_request hook for this batch.
            await asyncio.wait_for(batch.accepted.wait(), timeout=_ACCEPT_TIMEOUT)
        except asyncio.TimeoutError:
            if not batch.accepted.is_set():
                batch.questions.remove(question)
                return None
        except asyncio.CancelledError:
            if not batch.accepted.is_set():
                batch.questions.remove(question)
            raise
        event.should_call_llm(True)
        return batch
