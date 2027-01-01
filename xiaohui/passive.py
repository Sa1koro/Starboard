"""Limit and reuse image reads by AstrBot's passive group observer.

The observer in 4.29.4 / 4.30.5 runs at maxsize - 2 and reads Image.url
without going through agent image preparation. Stage a view of this event
only, with no global monkey patches, network I/O or change to source files.
"""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from dataclasses import dataclass, field
from hashlib import blake2s
from io import BytesIO

from .pictures import _decode_ref, group_caption, normalize_image
from .vision import ImageRead, VisionBridge


@dataclass(frozen=True)
class Preview:
    fingerprint: bytes
    url: str = ""
    resized: bool = False


def preview(ref: str, *, direct=False) -> Preview:
    data = _decode_ref(ref)
    fingerprint = blake2s(data, digest_size=16).digest()
    resize = False
    if not direct:
        try:
            from PIL import Image
        except ImportError:
            pass
        else:
            with Image.open(
                BytesIO(data), formats=("JPEG", "PNG", "GIF", "WEBP", "BMP")
            ) as im:
                # Keep long screenshots readable and animations in frame order.
                resize = 768 < max(im.size) <= 2 * min(im.size) and not getattr(
                    im, "is_animated", False
                )
    ordinary = data.startswith(b"\xff\xd8\xff") or (
        data.startswith(b"\x89PNG\r\n\x1a\n") and b"acTL" not in data[:65536]
    )
    if not resize and ordinary and len(data) < 1024 * 1024:
        return Preview(fingerprint)
    url, _ = normalize_image(data, edge=768 if resize else 2048)
    return Preview(fingerprint, url, resize)


@dataclass
class _Stage:
    event: object
    previous_record: str | None
    changes: list = field(default_factory=list)
    ticket: ImageRead | None = None
    original: object | None = None
    cleanup: ExitStack = field(default_factory=ExitStack)
    installed: bool = False


class PassivePreviews:
    queue_timeout = 8

    def __init__(self, vision: VisionBridge | None = None):
        self.vision = vision
        self.capacity = asyncio.Semaphore(2)
        self._staged: dict[int, _Stage] = {}
        self._closed = False

    async def stage(self, event, image_type, ltm):
        # Native history persists images at the same priority as the observer.
        # Never change history or pass previews to AstrBot's own random replies.
        active = ltm.get("active_reply") or {}
        if (
            self._closed
            or id(event) in self._staged
            or not ltm.get("group_icl_enable")
            or not ltm.get("image_caption")
            or not ltm.get("image_caption_provider_id")
            or ltm.get("group_message_history_enable")
            or (active.get("enable", True) and active.get("possibility_reply"))
            or event.get_extra("handlers_parsed_params", {})
        ):
            return
        chain = event.get_messages()
        if not isinstance(chain, list):
            return
        state = _Stage(event, event.get_extra("_group_context_record_id", None))
        self._staged[id(event)] = state
        try:
            await self._prepare(state, chain, image_type, ltm)
        except Exception:
            # Preserve the native path on unsupported inputs and host versions.
            self._discard(state)
        finally:
            if not state.installed:
                self._discard(state)

    async def _prepare(self, state, chain, image_type, ltm):
        event = state.event
        decision = event.get_extra("_xh_decision", None)
        direct = bool(
            getattr(event, "is_at_or_wake_command", False)
            or event.get_extra("_xh_previous", None)
            or getattr(decision, "action", None) in ("direct", "followup")
        )
        images = [
            (i, part) for i, part in enumerate(chain) if isinstance(part, image_type)
        ]
        prepared = []
        for i, part in images[:3]:
            if not hasattr(part, "model_copy"):
                continue
            ref = getattr(part, "url", None) or getattr(part, "file", None)
            if not ref:
                continue
            try:
                async with asyncio.timeout(3), self.capacity:
                    image = await asyncio.to_thread(preview, ref, direct=direct)
            except Exception:
                continue
            prepared.append((i, part, image))
            if image.url:
                state.changes.append(
                    (i, part, part.model_copy(update={"url": image.url}))
                )
        if not prepared or self._closed:
            return
        cached = None
        if self.vision and len(prepared) == len(images):
            if len(images) == 1:
                _, state.original, image = prepared[0]
                key = self._key(event, ltm, image)
            else:
                # Native records omit failed images. Never infer positions from
                # a partial batch, but still limit its sequential model calls.
                key = ("batch", id(event))
            try:
                async with asyncio.timeout(15 if direct else self.queue_timeout):
                    ticket = await self.vision.reads.reserve(key, passive=not direct)
            except TimeoutError:
                ticket = ""
            if isinstance(ticket, ImageRead):
                state.ticket = ticket
            else:
                from astrbot.api.message_components import Plain

                cached = ticket
                marker = f"[Image: {ticket}]" if ticket else "[Image]"
                state.changes = [(i, part, Plain(text=marker)) for i, part in images]
        if self._closed or self._staged.get(id(event)) is not state:
            return
        if not all(i < len(chain) and chain[i] is part for i, part in images):
            return
        if not state.changes and not state.ticket:
            return
        # The two hooks run in the same pipeline task. Release the permit even
        # if the host stops dispatching handlers, cancels or unloads the plugin.
        task = asyncio.current_task()

        def done(_):
            self._discard(state)

        task.add_done_callback(done)
        state.cleanup.callback(task.remove_done_callback, done)
        timer = asyncio.get_running_loop().call_later(60, self._discard, state)
        state.cleanup.callback(timer.cancel)
        for i, _, replacement in state.changes:
            chain[i] = replacement
        state.installed = True
        if self.vision:
            stats = self.vision.stats_for(event.unified_msg_origin)
            if cached is None:
                stats["resized"] += sum(image.resized for _, _, image in prepared)
            elif cached:
                stats["reused"] += 1
            else:
                stats["deferred"] += len(images)

    def _key(self, event, ltm, image):
        umo = event.unified_msg_origin
        prompt = ltm.get("image_caption_prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            config = self.vision.context.get_config(umo=umo)
            prompt = config.get("provider_settings", {}).get("image_caption_prompt", "")
        return (
            "native",
            umo,
            ltm["image_caption_provider_id"],
            prompt,
            image.fingerprint,
            image.resized,
        )

    def _discard(self, state):
        if self._staged.get(id(state.event)) is state:
            self.restore(state.event, capture=False)

    def restore(self, event, *, capture=True):
        state = self._staged.pop(id(event), None)
        if not state:
            return
        state.cleanup.close()
        caption = ""
        try:
            chain = event.get_messages()
            for _, original, replacement in state.changes:
                for i, part in enumerate(chain):
                    if part is replacement:
                        chain[i] = original
                        break
            if capture and state.ticket and state.original is not None:
                record = event.get_extra("_group_context_record_id", None)
                images = [p for p in chain if isinstance(p, type(state.original))]
                if (
                    record
                    and record != state.previous_record
                    and len(images) == 1
                    and images[0] is state.original
                ):
                    caption = group_caption(self.vision.context, event)
        finally:
            if state.ticket:
                self.vision.reads.finish(state.ticket, caption)

    def close(self):
        self._closed = True
        for state in list(self._staged.values()):
            self._discard(state)
        if self.vision:
            self.vision.reads.close()
