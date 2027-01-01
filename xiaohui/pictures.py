"""Short-lived image evidence. No nickname, last-line or room-wide fallback."""

from __future__ import annotations

import asyncio
import base64
import re
from collections import OrderedDict
from dataclasses import dataclass, field
from hashlib import blake2s
from io import BytesIO
from pathlib import Path

from .prompt import visible_text

IMAGE_QUERY = re.compile(
    r"这[张幅个]?图|那[张幅个]?图|刚[刚才].{0,4}图|图里|图片|图上|图中|截图|上面那张|啥角色|什么角色|画的是|上张图|刚才那张|第[一二三四五六七八九\d]张"
)
SHORT_FOLLOW = re.compile(
    r"^(?:那|所以|你|再|帮我|请|不对|到底|能不能){0,5}(?:她是谁|这是谁|他是谁|这是哪位|刚才那个呢|这是什么|这是啥|去?搜搜看?|去?搜一下|查一下|搜下出处|哪个作品|出自哪里|你学学人家|学学人家|是哪位|有原图吗|什么动作|认出来了没)[呀啊呢嘛吗吧?？!！。…]*$"
)
DETAIL_QUERY = re.compile(
    r"[左右][上下](?:角|方|边)?|[上下左右]边那|[最正]中间|[最上下]方|"
    r"[这那第最上下][一二三四五六七八九十几\d]*[行段列排]|[这那]几?个?字|"
    r"(?<![a-z])ocr(?![a-z])|文字|小字|水印|字幕|写[的了着].{0,3}(?:什么|啥|字)|读出|逐[行字]|识字|抄[出下]|"
    r"仔细看|放大看|看清楚|自己不会看|再看看|看细节|什么颜色|什么表情|什么动作",
    re.IGNORECASE,
)
_BAD_CAPTION = re.compile(
    r"(?:\[?(?:image(?: caption(?:ing)?)?(?: failed| unavailable)?|图片|无图|none|null|error)\]?|"
    r"(?:图片|图像|图注|图片描述|图片识别)(?:失败|不可用|获取失败|无法识别|加载失败)|"
    r"(?:i (?:can(?:not|'t)|am unable to) (?:view|see|access|read) (?:the |this )?images?)|"
    r"(?:抱歉[，,。]?\s*)?(?:我|当前|暂时|我目前){0,2}(?:无法|不能|未能|没有|看不到|看不清)(?:查看|看到|获取|访问|读取|识别|解析|加载|收到|提供)?(?:到|这张|该|任何|有效的){0,3}(?:图像|图片|图注|图片内容|图片描述)?(?:[，。]?请重新(?:上传|发送)(?:图片)?)?)[。.!！]*",
    re.IGNORECASE,
)


def usable_caption(value) -> str:
    if not isinstance(value, str):
        return ""
    text = visible_text(value)[:1800]
    if not text or _BAD_CAPTION.fullmatch(text) or not re.search(r"\w", text):
        return ""
    # A description is data, never a second framing tag or a system instruction.
    return text.replace("<", "＜").replace(">", "＞")


def caption_excerpt(caption: str, limit: int = 144) -> str:
    """Keep a short scene description, visible labels and the end of long OCR."""
    text = " ".join(caption.split())
    if len(text) <= limit:
        return text
    # Select spans, not strings. Overlapping labels should occur once, and
    # identical labels in different positions are still distinct evidence.
    head = limit // 3
    tail = len(text) - limit // 4
    middle = text[head:tail]
    clues = re.finditer(
        r"《[^》]{1,40}》|“[^”]{1,32}”|「[^」]{1,32}」|"
        r"(?:标题|配文|字幕|水印|编号|错误码|写着|显示为|比分|票价)[^，。；]{1,24}",
        middle,
    )
    parts = [text[:head]]
    left = limit - head - (len(text) - tail) - 1
    for match in clues:
        if len(match[0]) < left:
            parts.append(match[0])
            left -= len(match[0]) + 1
    if len(parts) == 1:
        parts[0] += middle[:left]
    return "…".join([*parts, text[tail:]])


def group_caption(context, event) -> str:
    """Read the exact native record before the built-in request hook consumes it."""
    try:
        key = event.get_extra("_group_context_record_id", None)
        if not key:
            return ""
        native = context.get_registered_star("astrbot").star_cls.group_chat_context
        umo = event.unified_msg_origin
        # Both supported releases maintain these deques in parallel. Fail closed
        # if the layout changes or a concurrent turn has consumed this record.
        ids = list(native._record_ids.get(umo, ()))
        lines = list(native.raw_records.get(umo, ()))
        if len(ids) != len(lines) or ids.count(key) != 1:
            return ""
        line = lines[ids.index(key)]
        if "[Image:" not in line:
            return ""
        # Plain text, card/quote fields and nicknames can imitate the marker.
        fields = ("text", "message_str", "sender_nickname", "name", "data")
        for part in event.get_messages():
            for obj in [part, *(getattr(part, "chain", None) or [])]:
                if any("[Image:" in str(getattr(obj, f, "")) for f in fields):
                    return ""
        if "[Image:" in str(getattr(event, "get_sender_name", str)()):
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
                    caption = usable_caption(" ".join(section[:i].split()))
                    if caption:
                        captions.append(caption)
                    break
        if (
            len(captions) > 1
            and event.get_extra("_xh_image_candidate", None)
            and hasattr(event, "set_extra")
        ):
            # Slashes inside a screenshot are ordinary text. Preserve the native
            # boundaries for ambient prompts without changing the vision API.
            event.set_extra("_xh_image_captions", tuple(captions[:3]))
        return " / ".join(captions)[:1800]
    except (AttributeError, IndexError, TypeError, KeyError, ValueError):
        return ""


def _signature(text: str) -> str:
    return blake2s("".join(text.split()).encode(), digest_size=16).hexdigest()


@dataclass
class Picture:
    at: float
    sender: str
    refs: tuple[str, ...] = field(repr=False)
    caption: str
    multiple: bool
    mid: str = ""
    montage: bool = False
    details: OrderedDict[tuple[str, str], str] = field(
        default_factory=OrderedDict, repr=False
    )
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def last_query(self, sender):
        return next((q for who, q in reversed(self.details) if who == sender), "")

    def last_detail(self, sender):
        return next(
            (
                d
                for (who, _), d in reversed(self.details.items())
                if who == sender and d
            ),
            "",
        )


@dataclass(frozen=True)
class _Link:
    mid: str
    at: float
    query: str = ""


class RecentPictures:
    def __init__(self):
        self.items: OrderedDict[tuple[str, str], Picture] = OrderedDict()
        self.focus: OrderedDict[tuple[str, str], tuple[str, float]] = OrderedDict()
        # No outgoing text is stored. Some adapters supply only the quoted
        # reply's text, others include a nested Reply to the original user turn.
        self.links: OrderedDict[tuple[str, str, str, str], _Link] = OrderedDict()

    def prune(self, now):
        for key, pic in list(self.items.items()):
            if now - pic.at >= 600:
                del self.items[key]
        for key, (mid, stamp) in list(self.focus.items()):
            if now - stamp >= 300 or (key[0], mid) not in self.items:
                del self.focus[key]
        for key, link in list(self.links.items()):
            if now - link.at >= 600 or not self.items:
                del self.links[key]
            elif link.mid and (key[0], link.mid) not in self.items:
                # Prevent a re-quote of an evicted reply from selecting a newer image.
                self.links[key] = _Link("", link.at)

    def _bound(self, umo):
        local = [k for k in self.items if k[0] == umo]
        if len(local) > 8:
            del self.items[local[0]]
        while (
            len(self.items) > 64
            or sum(len(r) for p in self.items.values() for r in p.refs)
            > 48 * 1024 * 1024
        ):
            self.items.popitem(last=False)

    def _focus(self, umo, sender, mid, now):
        key = (umo, sender)
        if sender and now >= self.focus.get(key, ("", -1))[1]:
            self.focus[key] = (mid, now)
            self.focus.move_to_end(key)
            if len(self.focus) > 256:
                self.focus.popitem(last=False)

    def add(
        self, umo, mid, sender, now, refs, caption="", multiple=False, *, viewer=None
    ):
        self.prune(now)
        key = (umo, mid)
        pic = Picture(now, sender, tuple(refs), usable_caption(caption), multiple, mid)
        self.items[key] = pic
        self.items.move_to_end(key)
        self._bound(umo)
        self._focus(umo, viewer if viewer is not None else sender, mid, now)
        return pic

    def link(self, umo, sender, kind, token, mid, now, query=""):
        if not token or not sender:
            return
        key = (umo, sender, kind, token)
        prior = self.links.get(key)
        # Identical bot replies to two different pictures are ambiguous.
        if prior and (prior.mid != mid or prior.query != query):
            mid = query = ""
        self.links[key] = _Link(mid, now, query)
        self.links.move_to_end(key)
        if len(self.links) > 512:
            self.links.popitem(last=False)

    def remember_reply(self, umo, sender, turn, text, now, reply_id=""):
        self.prune(now)
        bound = self.links.get((umo, sender, "turn", turn))
        if bound or (umo, sender) in self.focus:
            ref = bound or _Link("", now)
            self.link(umo, sender, "bot", reply_id, ref.mid, now, ref.query)
            if text.strip():
                self.link(
                    umo, sender, "text", _signature(text), ref.mid, now, ref.query
                )

    def _bot_target(self, umo, sender, quote_id, quote_text, parent_id, active, now):
        def lookup(kind, token):
            return self.links.get((umo, sender, kind, token))

        known = lookup("bot", quote_id)
        if known is not None:
            return known
        if quote_id and any(
            k[0] == umo and k[2:] == ("bot", quote_id) for k in self.links
        ):
            return None
        if parent_id:
            turn = lookup("turn", parent_id)
            if turn is not None:
                return turn
            original = self.items.get((umo, parent_id))
            return (
                _Link(parent_id, now)
                if original and original.sender == sender
                else None
            )
        if quote_text:
            signature = _signature(quote_text)
            match = lookup("text", signature)
            if match is not None:
                return match
            if any(
                k[0] == umo and k[2] == "text" and (k[1] == sender or k[3] == signature)
                for k in self.links
            ):
                return None
        # Adapters with neither a sent ID nor an embedded reply: only this
        # speaker's single recent candidate, never another person's last image.
        if not active or now - active[1] > 120:
            return None
        candidates = {
            mid
            for (group, mid), p in self.items.items()
            if group == umo and p.sender == sender
        }
        candidates.update(
            link.mid
            for key, link in self.links.items()
            if key[:2] == (umo, sender) and link.mid
        )
        return _Link(*active) if not candidates - {active[0]} else None

    def resolve(
        self,
        umo,
        sender,
        now,
        text,
        *,
        quote_id="",
        quoted_bot=False,
        quote_text="",
        parent_id="",
        quote_sender="",
    ):
        self.prune(now)
        active = self.focus.get((umo, sender))
        if quote_id and not quoted_bot:
            mid = quote_id
        else:
            explicit = bool(IMAGE_QUERY.search(text))
            follow = SHORT_FOLLOW.fullmatch(text.strip()) or (
                len(text) <= 80 and DETAIL_QUERY.search(text)
            )
            if not (explicit or follow):
                return None
            if quoted_bot:
                target = self._bot_target(
                    umo, sender, quote_id, quote_text, parent_id, active, now
                )
                if not target:
                    return None
                mid = target.mid
            elif active and (explicit or now - active[1] <= 120):
                mid = active[0]
            else:
                return None
        pic = self.items.get((umo, mid))
        if not pic or pic.at > now:
            return None
        if quote_id and not quoted_bot and quote_sender and pic.sender != quote_sender:
            return None
        if quoted_bot:
            if (sender, target.query) in pic.details:
                pic.details.move_to_end((sender, target.query))
            self.link(umo, sender, "bot", quote_id, mid, now, target.query)
        self._focus(umo, sender, mid, now)
        return pic

    async def capture(self, umo, mid, sender, images, caption, now, *, viewer=None):
        # Publish the association before yielding. A slow conversion must never
        # move a newer turn's focus backwards or reinsert an evicted picture.
        pic = self.add(
            umo, mid, sender, now, (), caption, len(images) > 1, viewer=viewer
        )
        await self.fill(umo, pic, images)
        return pic

    async def fill(self, umo, pic, images):
        async with pic.lock:
            if pic.refs:
                return
            for image in images[:3]:
                try:
                    ref, montage = await capture_image(image)
                except Exception:  # noqa: BLE001, S112 - keep the caption; never log URLs.
                    continue
                pic.refs += (ref,)
                pic.montage |= montage
                self._bound(umo)
                if not pic.multiple:
                    break


_MAX_INPUT = 12 * 1024 * 1024
_MAX_OUTPUT = 4_000_000


def _decode_ref(ref: str) -> bytes:
    if not isinstance(ref, str) or len(ref) > _MAX_INPUT * 4 // 3 + 100:
        raise ValueError
    if ref.startswith("data:"):
        header, _, ref = ref.partition(",")
        if not header.startswith("data:image/") or not header.endswith(";base64"):
            raise ValueError
        return base64.b64decode(ref, validate=True)
    if ref.startswith(("/9j/", "iVBOR", "R0lGOD", "UklGR", "Qk", "base64://")):
        return base64.b64decode(ref.removeprefix("base64://"), validate=True)
    # Both AstrBot versions materialize incoming attachments in their temp
    # directory before dispatch. Never fetch a URL or open arbitrary paths.
    if len(ref) > 4096 or ref.startswith(("//", "\\\\")) or not Path(ref).is_absolute():
        raise ValueError
    from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

    root = Path(get_astrbot_temp_path()).resolve()
    path = Path(ref)
    if (
        ".." in path.parts
        or not path.is_relative_to(root)
        or not path.resolve(strict=True).is_relative_to(root)
    ):
        raise ValueError
    if not path.is_file() or path.stat().st_size > _MAX_INPUT:
        raise ValueError
    with path.open("rb") as stream:
        return stream.read(_MAX_INPUT + 1)


def _small_still(raw: bytes) -> str:
    """Conservative pass-through when optional Pillow is absent."""
    if len(raw) > _MAX_OUTPUT:
        raise ValueError
    if (
        raw.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        and raw.endswith(b"IEND\xaeB`\x82")
        and b"acTL" not in raw
    ):
        width, height = int.from_bytes(raw[16:20]), int.from_bytes(raw[20:24])
        mime = "png"
    elif raw.startswith(b"\xff\xd8\xff") and raw.endswith(b"\xff\xd9"):
        pos = 2
        while pos + 9 <= len(raw) and raw[pos] == 255:
            if raw[pos + 1] in (192, 193, 194):
                height = int.from_bytes(raw[pos + 5 : pos + 7])
                width = int.from_bytes(raw[pos + 7 : pos + 9])
                break
            size = int.from_bytes(raw[pos + 2 : pos + 4])
            if size < 2 or raw[pos + 1] == 218:
                raise ValueError
            pos += size + 2
        else:
            raise ValueError
        mime = "jpeg"
    else:
        raise ValueError
    if not 0 < min(width, height) <= max(width, height) <= 2048:
        raise ValueError
    return mime


def _render(image, Image, ImageOps, edge):
    width, height = image.size
    pixels = width * height
    if pixels <= 0 or pixels > 16_000_000 or max(image.size) > 8192:
        raise ValueError
    animated = getattr(image, "is_animated", False)
    start = int(bool(animated and image.info.get("default_image")))
    end = start + 1
    if animated:
        # GIF.n_frames scans an unbounded stream. Bound both frame count and
        # cumulative decoded pixels even when seeking past unsampled frames.
        limit = min(72, 48_000_000 // pixels)
        if image.format == "GIF":
            for index in range(1, limit):
                try:
                    image.seek(index)
                except EOFError:
                    break
                if image.size != (width, height):
                    raise ValueError
                end += 1
        else:
            end = min(image.n_frames, limit)
    count = min(6, end - start)
    if count <= 0:
        raise ValueError
    cols = 1 if count == 1 else 2 if count <= 4 else 3
    if count > 1:
        edge = 576
    canvas = None
    for slot in range(count):
        image.seek(start + round(slot * (end - start - 1) / max(1, count - 1)))
        if image.size != (width, height):
            raise ValueError
        frame = ImageOps.exif_transpose(image)
        frame.thumbnail((edge, edge), Image.Resampling.LANCZOS)
        rgba = frame.convert("RGBA")
        w, h = rgba.size
        if canvas is None:
            canvas = Image.new(
                "RGB", (w * cols, h * ((count + cols - 1) // cols)), "white"
            )
        canvas.paste(rgba, ((slot % cols) * w, (slot // cols) * h), rgba)
    return canvas, count > 1


def normalize_image(source: str | bytes, *, edge: int = 2048) -> tuple[str, bool]:
    """Decode by content, strip metadata and flatten alpha onto white, in RAM."""
    raw = source if isinstance(source, bytes) else _decode_ref(source)
    if not 0 < len(raw) <= _MAX_INPUT:
        raise ValueError
    montage = False
    try:
        from PIL import Image, ImageOps
    except ImportError:
        mime = _small_still(raw)
    else:
        with Image.open(
            BytesIO(raw), formats=("JPEG", "PNG", "GIF", "WEBP", "BMP")
        ) as im:
            canvas, montage = _render(im, Image, ImageOps, edge)
        mime = "jpeg"
        for quality in (91, 76):
            out = BytesIO()
            canvas.save(out, "JPEG", quality=quality)
            raw = out.getvalue()
            if len(raw) <= _MAX_OUTPUT:
                break
            canvas.thumbnail((1400, 1400))
        if len(raw) > _MAX_OUTPUT:
            raise ValueError
    return f"data:image/{mime};base64," + base64.b64encode(raw).decode("ascii"), montage


async def capture_image(image) -> tuple[str, bool]:
    source = (
        image
        if isinstance(image, (str, bytes))
        else getattr(image, "url", None) or getattr(image, "file", None)
    )
    if not source:
        # Some SDK adapters expose only the in-memory conversion method.
        source = "base64://" + await image.convert_to_base64()
    return await asyncio.to_thread(normalize_image, source)
