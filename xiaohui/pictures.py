"""Group-scoped, short-lived image references and reusable passive captions."""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass

IMAGE_QUERY = re.compile(
    r"这[张幅个]?图|那[张幅个]?图|刚[刚才].{0,4}图|图里|图片|图上|上面那张|啥角色|什么角色|画的是|上张图|刚才那张|第[一二三四五六七八九\d]张"
)
SHORT_FOLLOW = re.compile(
    r"^(?:那|所以|你|再|帮我|请|不对|到底|能不能){0,5}(?:她是谁|这是谁|他是谁|这是哪位|这是谁啊|刚才那个呢|这是什么|这是啥|搜搜看|去搜搜看|搜一下|查一下|你学学人家|学学人家|是哪位|有原图吗|什么动作|认出来了没)[呀啊呢嘛吗吧?？!！。…]*$"
)


def group_caption(context, event) -> str:
    """Reuse the builtin record for this event only. Never guess by nickname or last line."""
    key = event.get_extra("_group_context_record_id", None)
    if not key:
        return ""
    try:
        native = context.get_registered_star("astrbot").star_cls.group_chat_context
        umo = event.unified_msg_origin
        # Snapshot without yielding while the builtin record still exists (AstrBot v4.29.4).
        ids = list(native._record_ids.get(umo, ()))
        lines = list(native.raw_records.get(umo, ()))
        if len(ids) != len(lines) or key not in ids:
            return ""
        line = lines[ids.index(key)]
        if "[Image:" not in line:
            return ""
        # Text typed by the author is never itself a caption.
        if any("[Image:" in str(getattr(c, "text", "")) for c in event.get_messages()):
            return ""
        captions = []
        for section in line.split("[Image:")[1:]:
            depth = 1
            for i, char in enumerate(section):
                if char == "[":
                    depth += 1
                elif char == "]":
                    depth -= 1
                if not depth:
                    captions.append(" ".join(section[:i].split()))
                    break
        return " / ".join(captions)[:1100]
    except (AttributeError, IndexError, TypeError, KeyError, ValueError):
        return ""


@dataclass
class Picture:
    at: float
    sender: str
    refs: tuple[str, ...]
    caption: str
    multiple: bool


class RecentPictures:
    def __init__(self):
        self.items: OrderedDict[tuple[str, str], Picture] = OrderedDict()
        self.focus: dict[tuple[str, str], tuple[str, float]] = {}

    def prune(self, now):
        for key, pic in list(self.items.items()):
            if now - pic.at >= 600:
                del self.items[key]
        for key, (mid, stamp) in list(self.focus.items()):
            if now - stamp >= 300 or (key[0], mid) not in self.items:
                del self.focus[key]

    def add(self, umo, mid, sender, now, refs, caption="", multiple=False):
        self.prune(now)
        key = (umo, mid)
        self.items[key] = Picture(now, sender, tuple(refs), caption, multiple)
        self.items.move_to_end(key)
        local = [k for k in self.items if k[0] == umo]
        if len(local) > 8:
            del self.items[local[0]]
        # Bounded even across many simultaneous groups, including base64 overhead.
        while (
            len(self.items) > 64
            or sum(len(r) for p in self.items.values() for r in p.refs)
            > 48 * 1024 * 1024
        ):
            self.items.popitem(last=False)
        if now >= self.focus.get((umo, sender), ("", -1))[1]:
            self.focus[umo, sender] = (mid, now)

    def resolve(self, umo, sender, now, text, *, quote_id="", quoted_bot=False):
        self.prune(now)
        if quote_id and (umo, quote_id) in self.items:
            mid = quote_id
        elif quote_id and not quoted_bot:
            return None
        else:
            explicit = bool(IMAGE_QUERY.search(text))
            follow = bool(SHORT_FOLLOW.fullmatch(text.strip()))
            if not (explicit or follow):
                return None
            active = self.focus.get((umo, sender))
            if active and (explicit or now - active[1] <= 120):
                mid = active[0]
            else:
                choices = [
                    k[1]
                    for k, pic in self.items.items()
                    if k[0] == umo and now - pic.at < 120
                ]
                if len(choices) != 1 or not explicit:
                    return None
                mid = choices[0]
        pic = self.items.get((umo, mid))
        if pic:
            self.focus[umo, sender] = (mid, now)
        return pic

    async def capture(self, umo, mid, sender, images, caption, now):
        refs = []
        for image in images[:3]:
            try:
                # The SDK resolves the same incoming attachment the bot already received.
                raw = await image.convert_to_base64()
                if len(raw) <= 5_500_000 and raw.startswith(
                    ("/9j/", "iVBOR", "R0lGOD", "UklGR")
                ):
                    refs.append("base64://" + raw)
            except Exception:  # noqa: BLE001, S112 - missing images fall back to their captions
                continue
        self.add(umo, mid, sender, now, refs, caption, len(images) > 1)
