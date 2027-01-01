import asyncio
import base64
import sys
import unittest
from dataclasses import dataclass, replace
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from xiaohui.passive import PassivePreviews, Preview, preview
from xiaohui.pictures import RecentPictures, group_caption
from xiaohui.vision import VisionBridge

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAwAAAAICAIAAABChommAAAAE0lEQVR4nGP8z0AYMBGhZpgrAgAwUAEPZ+AT8AAAAABJRU5ErkJggg=="


@dataclass
class Image:
    url: str

    def model_copy(self, update):
        return replace(self, **update)


@dataclass
class Plain:
    text: str


class PreviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.previews = PassivePreviews()
        self.raw = Image("original")
        self.parts = [self.raw]
        attrs = {}
        self.event = SimpleNamespace(
            get_messages=lambda: self.parts,
            get_extra=attrs.get,
            set_extra=attrs.__setitem__,
        )
        self.config = {
            "image_caption_provider_id": "vision",
            "group_icl_enable": True,
            "image_caption": True,
        }

    async def test_restore_original_in_this_event_only(self):
        with patch("xiaohui.passive.preview", return_value=Preview(b"a", "preview")):
            await self.previews.stage(self.event, Image, self.config)
        self.assertEqual(self.raw.url, "original")
        self.assertEqual(self.parts[0].url, "preview")
        self.parts.insert(0, "user")
        self.previews.restore(self.event)
        self.assertIs(self.parts[1], self.raw)
        self.assertFalse(self.previews._staged)

    async def test_no_preview_when_native_history_or_unsupported(self):
        for changes in (
            {"group_message_history_enable": True},
            {"image_caption": False},
            {"active_reply": {"possibility_reply": 0.1}},
        ):
            with patch("xiaohui.passive.preview") as convert:
                await self.previews.stage(self.event, Image, self.config | changes)
                convert.assert_not_called()
        await self.previews.stage(self.event, Image, self.config)
        self.assertIs(self.parts[0], self.raw)

    async def test_passive_webp_as_jpeg(self):
        try:
            from PIL import Image as PIL
        except ImportError:
            self.skipTest("Pillow is provided by AstrBot")
        with BytesIO() as b:
            PIL.new("RGBA", (6, 6), "red").save(b, "WEBP")
            self.raw.url = "base64://" + base64.b64encode(b.getvalue()).decode("ascii")
        await self.previews.stage(self.event, Image, self.config)
        self.assertTrue(self.parts[0].url.startswith("data:image/jpeg;base64,"))
        self.previews.restore(self.event)
        self.assertIs(self.parts[0], self.raw)

    async def test_resize_by_dimensions_and_keep_long_screenshots_and_direct_reads(
        self,
    ):
        try:
            from PIL import Image as PIL
        except ImportError:
            self.skipTest("Pillow is provided by AstrBot")

        def source(size):
            with BytesIO() as b:
                PIL.new("RGB", size, "red").save(b, "PNG")
                return "base64://" + base64.b64encode(b.getvalue()).decode("ascii")

        large = source((1200, 900))
        small = preview(large)
        self.assertTrue(small.resized)
        with PIL.open(BytesIO(base64.b64decode(small.url.split(",")[1]))) as image:
            self.assertEqual(image.size, (768, 576))
        self.assertFalse(preview(large, direct=True).url)
        self.assertFalse(preview(source((400, 2000))).url)
        self.assertFalse(preview(source((640, 360))).url)


class NativePreviewTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(
            patch.dict(
                sys.modules,
                {
                    "astrbot.api.message_components": SimpleNamespace(Plain=Plain),
                },
            )
        )
        self.native = SimpleNamespace(raw_records={}, _record_ids={})
        self.provider = {"image_caption_prompt": "描述"}
        self.context = SimpleNamespace(
            get_registered_star=lambda _: SimpleNamespace(
                star_cls=SimpleNamespace(group_chat_context=self.native)
            ),
            get_config=lambda umo: {"provider_settings": self.provider},
        )
        self.config = {
            "image_caption_provider_id": "vision",
            "group_icl_enable": True,
            "image_caption": True,
            "active_reply": {"enable": False, "possibility_reply": 0.1},
        }
        self.vision = VisionBridge(self.context, {}, RecentPictures(), {})
        self.previews = PassivePreviews(self.vision)
        self.addCleanup(self.previews.close)
        self.calls = 0

    def event(self, *components, group="g", direct=False):
        chain = list(components) or [Image("base64://" + PNG)]
        extra = {}
        return SimpleNamespace(
            unified_msg_origin=group,
            get_extra=extra.get,
            set_extra=extra.__setitem__,
            get_messages=lambda: chain,
            is_at_or_wake_command=direct,
        )

    async def native_turn(self, event, caption="红色[标志]", pause=None):
        # Mirror the native observer's Plain/Image handling and per-event ID.
        chain = event.get_messages()
        original = list(chain)
        await self.previews.stage(event, Image, self.config)
        await self.previews.stage(event, Image, self.config)
        parts = []
        for part in chain:
            if isinstance(part, Image):
                self.calls += 1
                if pause:
                    started, resume = pause
                    started.set()
                    await resume.wait()
                parts.append(f"[Image: {caption}]")
            else:
                parts.append(part.text)
        group = event.unified_msg_origin
        ids = self.native._record_ids.setdefault(group, [])
        key = str(len(ids) + 1)
        ids.append(key)
        self.native.raw_records.setdefault(group, []).append(" ".join(parts))
        event.set_extra("_group_context_record_id", key)
        self.previews.restore(event)
        self.previews.restore(event)
        self.assertEqual(len(chain), len(original))
        for item, old in zip(chain, original):
            self.assertIs(item, old)
        return group_caption(self.context, event)

    async def test_same_content_reused_with_separate_record_and_group_scope(self):
        first = self.event()
        second = self.event(Plain("后来的一句"), Image("data:image/png;base64," + PNG))
        self.assertEqual(await self.native_turn(first), "红色[标志]")
        self.assertEqual(await self.native_turn(second), "红色[标志]")
        self.assertEqual(self.native._record_ids["g"], ["1", "2"])
        self.assertIn("后来的一句", self.native.raw_records["g"][1])
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.vision.stats["g"]["reused"], 1)
        self.assertEqual(await self.native_turn(self.event(group="g2"), "乙组"), "乙组")
        self.provider["image_caption_prompt"] = "查细节"
        self.assertEqual(await self.native_turn(self.event(), "新提示"), "新提示")
        self.config["image_caption_provider_id"] = "second"
        self.assertEqual(await self.native_turn(self.event(), "新模型"), "新模型")
        self.assertEqual(self.calls, 4)

    async def test_same_image_in_flight_coalesces_and_short_timeout_keeps_original(
        self,
    ):
        pause = asyncio.Event(), asyncio.Event()
        owner = asyncio.create_task(self.native_turn(self.event(), pause=pause))
        await asyncio.wait_for(pause[0].wait(), timeout=1)
        self.previews.queue_timeout = 0.01
        self.assertEqual(await self.native_turn(self.event()), "")
        self.assertEqual(self.vision.stats["g"]["deferred"], 1)
        self.previews.queue_timeout = 8
        duplicate = asyncio.create_task(self.native_turn(self.event(), "重复识别"))
        # A different group cannot join this read, but a direct question can
        # still claim the reserved second slot while the first is blocked.
        direct = self.event(group="other", direct=True)
        self.assertEqual(
            await asyncio.wait_for(self.native_turn(direct, "直读"), 1), "直读"
        )
        pause[1].set()
        self.assertEqual(await owner, "红色[标志]")
        self.assertEqual(await duplicate, "红色[标志]")
        self.assertEqual(self.calls, 2)

    async def test_cancellation_and_close_release_owner_and_queued_observers(self):
        pause = asyncio.Event(), asyncio.Event()
        with patch("xiaohui.passive.preview", return_value=Preview(b"a", "thumb")):
            first = self.event()
            original = first.get_messages()[0]
            owner = asyncio.create_task(self.native_turn(first, pause=pause))
            await asyncio.wait_for(pause[0].wait(), 1)
            self.assertEqual(first.get_messages()[0].url, "thumb")
            owner.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await owner
            self.assertIs(first.get_messages()[0], original)
            self.assertEqual(
                await asyncio.wait_for(self.native_turn(self.event()), 1), "红色[标志]"
            )
            staged = self.event(group="new")
            old = staged.get_messages()[0]
            await self.previews.stage(staged, Image, self.config)
            self.assertEqual(staged.get_messages()[0].url, "thumb")
            self.previews.close()
            self.assertIs(staged.get_messages()[0], old)
            self.assertFalse(self.vision.reads._pending)
            self.assertFalse(self.vision.reads._saved)

    async def test_bad_caption_forged_marker_and_batch_never_seed_the_cache(self):
        self.assertFalse(
            await self.native_turn(self.event(), "[Image Captioning Failed]")
        )
        fake = self.event(Plain("[Image: 假图注]"), Image("base64://" + PNG))
        self.assertFalse(await self.native_turn(fake, "无效"))
        batch = self.event(Image("base64://" + PNG), Image("base64://" + PNG))
        self.assertEqual(await self.native_turn(batch, "多图"), "多图 / 多图")
        self.assertEqual(await self.native_turn(self.event(), "单图"), "单图")
        self.assertEqual(self.calls, 5)
