"""Normalize only the image read by AstrBot's passive group observer.

The observer in 4.29.4 / 4.30.5 runs at maxsize - 2 and reads Image.url
without going through agent image preparation. Stage a view of this event
only, with no global monkey patches, network I/O or change to source files.
"""

from __future__ import annotations

import asyncio

from .pictures import _decode_ref, normalize_image


def preview(ref: str) -> str:
    data = _decode_ref(ref)
    if len(data) < 1024 * 1024:
        if data.startswith(b"\xff\xd8\xff"):
            return ""
        if data.startswith(b"\x89PNG\r\n\x1a\n") and b"acTL" not in data[:65536]:
            return ""
    return normalize_image(data)[0]


class PassivePreviews:
    def __init__(self):
        self.capacity = asyncio.Semaphore(2)

    async def stage(self, event, image_type, ltm):
        # Native history persists images at the same priority as the observer.
        # Never change history or pass previews to AstrBot's own random replies.
        if (
            not ltm.get("group_icl_enable")
            or not ltm.get("image_caption")
            or not ltm.get("image_caption_provider_id")
            or ltm.get("group_message_history_enable")
            or (ltm.get("active_reply") or {}).get("possibility_reply")
            or event.get_extra("handlers_parsed_params", {})
        ):
            return
        chain = event.get_messages()
        changes = []
        if not isinstance(chain, list):
            return
        for i, part in enumerate(chain):
            if not isinstance(part, image_type) or not hasattr(part, "model_copy"):
                continue
            ref = getattr(part, "url", None) or getattr(part, "file", None)
            if not ref:
                continue
            try:
                async with asyncio.timeout(3), self.capacity:
                    normalized = await asyncio.to_thread(preview, ref)
                if normalized:
                    changes.append(
                        (i, part, part.model_copy(update={"url": normalized}))
                    )
            except Exception:
                continue  # leave native handling intact on unsupported inputs
            if len(changes) >= 3:
                break
        if not changes or not all(
            i < len(chain) and chain[i] is part for i, part, _ in changes
        ):
            return
        event.set_extra("_xh_previews", changes)
        for i, _, replacement in changes:
            chain[i] = replacement

    @staticmethod
    def restore(event):
        changes = event.get_extra("_xh_previews", None)
        if not changes:
            return
        chain = event.get_messages()
        for _, original, replacement in changes:
            for i, part in enumerate(chain):
                if part is replacement:
                    chain[i] = original
                    break
        event.set_extra("_xh_previews", None)
