"""The logo: its one drawing, the files written from it, and the places that carry the mark."""

import importlib.util
import re
import struct
import sys
import unittest
import zlib
from pathlib import Path

from tools.package_plugin import FILES

ROOT = Path(__file__).resolve().parents[1]
BRAND = ROOT / "docs" / "assets" / "brand"
SYSTEM = ROOT / "design" / "system"
DESK = (0x5C, 0x6C, 0x9C)  # --sb-bg of the paper look: the desk the stickers lie on


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def first_pixel(data: bytes) -> tuple:
    """The top-left pixel of an 8-bit PNG, as RGBA. Every row filter leaves the first pixel of the first row as it is."""
    width, height, depth, colour = struct.unpack(">IIBB", data[16:26])
    assert depth == 8 and colour in (2, 6), (depth, colour)
    packed, at = b"", 8
    while at < len(data):
        size, kind = struct.unpack(">I4s", data[at : at + 8])
        if kind == b"IDAT":
            packed += data[at + 8 : at + 8 + size]
        at += 12 + size
    row = zlib.decompressobj().decompress(packed, 8)
    return tuple(row[1:4]) + ((row[4],) if colour == 6 else (255,))


class Logo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load("logo_export")
        cls.page = cls.tool.PAGE.read_text(encoding="utf8")
        cls.paper = (SYSTEM / "theme-paper.css").read_text(encoding="utf8")
        found = re.findall(r'<svg class="sb-logo".*?</svg>', cls.page, re.S)
        cls.plate = re.sub(r">\s+<", "><", found[0])

    def test_text_outputs_match_the_drawing(self):
        self.assertEqual(self.tool.stale(), [], "run: python tools/logo_export.py --text, then design/system/bundle.py")

    def test_every_picture_has_its_block_and_no_other(self):
        on_page = re.findall(r'data-out="([a-z-]+)"', self.page)
        self.assertEqual(sorted(block for _, block, *_ in self.tool.PNG.values()), sorted(on_page))

    def test_pictures_are_the_size_they_are_used_at(self):
        for name, (folder, _, width, height, _) in self.tool.PNG.items():
            with self.subTest(name):
                data = (folder / name).read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertEqual(struct.unpack(">II", data[16:24]), (width, height))
                self.assertLess(len(data), 300 * 1024)

    def test_icons_fill_their_square_and_cut_pictures_have_clear_corners(self):
        # AstrBot rounds the logo's corners itself and a phone rounds the touch icon: a clear corner would show as a notch.
        for name in ("logo.png", "avatar.png", "touch-icon.png", "social-preview.png"):
            with self.subTest(name):
                self.assertEqual(first_pixel((self.tool.PNG[name][0] / name).read_bytes()), DESK + (255,))
        for name in ("favicon.png", "family.png"):
            with self.subTest(name):
                self.assertEqual(first_pixel((BRAND / name).read_bytes())[3], 0)

    def test_brand_folder_holds_what_the_tool_writes_and_no_other(self):
        made = {path.name for path in self.tool.SVG if path.parent == BRAND}
        made |= {name for name, (folder, *_) in self.tool.PNG.items() if folder == BRAND}
        self.assertEqual(made, {path.name for path in BRAND.iterdir()})

    def test_plugin_icons_are_where_astrbot_looks_and_in_the_package(self):
        self.assertIn("logo.png", FILES)  # AstrBot takes the plugin's icon from this name in the plugin's root.
        self.assertEqual(self.tool.PNG["logo.png"][0], ROOT)
        metadata = (ROOT / "metadata.yaml").read_text(encoding="utf8")
        icons = re.findall(r"^\s+icon:\s*(\S+)\s*$", metadata, re.M)
        self.assertIn("views/starboard/icon.svg", icons)
        for icon in icons:
            with self.subTest(icon):
                self.assertTrue((ROOT / icon).is_file())
                self.assertIn(icon, FILES)

    def test_sidebar_icon_stands_alone(self):
        icon = (ROOT / "views" / "starboard" / "icon.svg").read_text(encoding="utf8")
        self.assertEqual(icon, (BRAND / "icon.svg").read_text(encoding="utf8"))
        # AstrBot shows it through <img> at 18 px: it cannot reach outside the file, and it cannot take the text colour.
        for banned in ("<use", "href", "url(", "<script", "<style", "<image", "class=", "currentColor"):
            self.assertNotIn(banned, icon)
        self.assertIn('viewBox="0 0 32 32"', icon)
        self.assertLess(len(icon.encode("utf8")), 2048)

    def test_plate_mark_is_the_same_wherever_it_is_written(self):
        for name in ("design/pages/index.html", "design/system/index.html", "design/art/index.html", "design/logo/index.html", "design/site/index.html"):
            found = re.findall(r'<svg class="sb-logo".*?</svg>', (ROOT / name).read_text(encoding="utf8"), re.S)
            self.assertTrue(found, name)
            for mark in found:
                self.assertEqual(re.sub(r">\s+<", "><", mark), self.plate, name)

    def test_every_look_colours_the_plate_mark(self):
        ids = self.tool.shapes()
        self.assertIn(f'class="st" transform="translate(22.2 17) rotate(10) scale(.6)" d="{ids["lg-star"].get("d")}"', self.plate)
        self.assertIn(f'd="{ids["lg-star-fold"].get("d")}"', self.plate)
        for part in ("ln", "ln bars", "ln bars2", "st", "st2"):
            self.assertIn(f'class="{part}"', self.plate)
        for look in ("paper", "lobby", "tablet"):
            css = (SYSTEM / f"theme-{look}.css").read_text(encoding="utf8")
            for part in ("st", "st2"):  # Without its own colour the star falls back to the text colour.
                self.assertIn(f"[data-look={look}] .sb-logo .{part}{{", css)

    def test_paper_look_takes_its_stickers_from_the_drawing(self):
        for name in ("star", "board", "first-star", "scope"):
            self.assertIn(f"[data-look=paper] .sb-sticker[data-s={name}]{{background-image:var(--pp-st-{name})}}", self.paper)
        for prop in self.tool.CSS:
            self.assertEqual(len(re.findall(rf'(?m)^\s*{re.escape(prop)}:url\("data:image/svg\+xml,', self.paper)), 1, prop)
        showcase = (SYSTEM / "index.html").read_text(encoding="utf8")
        for name in ("board", "first-star", "scope"):
            self.assertIn(f'data-s="{name}"', showcase)

    def test_brand_page_shows_the_family_and_says_what_is_in_it(self):
        brand = (ROOT / "docs" / "brand.md").read_text(encoding="utf8")
        tag = re.search(r'<img src="assets/brand/family\.png"[^>]*>', brand)
        self.assertIsNotNone(tag)
        self.assertGreater(len(re.search(r'alt="([^"]*)"', tag[0])[1]), 40)
        for mark in ("星空板", "第一颗星", "屋顶的望远镜"):
            self.assertIn(mark, brand)


if __name__ == "__main__":
    unittest.main()
