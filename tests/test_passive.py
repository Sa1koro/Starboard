import base64
import unittest
from dataclasses import dataclass, replace
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from xiaohui.passive import PassivePreviews


@dataclass
class Image:
    url: str

    def model_copy(self, update):
        return replace(self, **update)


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
        with patch("xiaohui.passive.preview", return_value="preview"):
            await self.previews.stage(self.event, Image, self.config)
        self.assertEqual(self.raw.url, "original")
        self.assertEqual(self.parts[0].url, "preview")
        self.parts.insert(0, "user")
        self.previews.restore(self.event)
        self.assertIs(self.parts[1], self.raw)
        self.assertIsNone(self.event.get_extra("_xh_previews"))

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
