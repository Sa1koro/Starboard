"""The drawn pictures in docs/assets/art, the index of all pictures, and the README's use of them.

The logo's own files are checked in tests/test_logo.py; here they only count as pictures the index may name."""

import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
ART = ASSETS / "art"


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class DocArt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shots = load("panel_shots")  # doc_art imports it by this name.
        cls.tool = load("doc_art")
        cls.logo = load("logo_export")
        cls.index = (ASSETS / "README.md").read_text(encoding="utf8")
        cls.readme = (ROOT / "README.md").read_text(encoding="utf8")

    def test_files_are_the_ones_the_tool_draws(self):
        self.assertEqual(sorted(self.tool.ART), sorted(path.name for path in ART.iterdir()))

    def test_every_piece_is_on_the_art_page_and_no_other(self):
        page = self.tool.PAGE.read_text(encoding="utf8")
        on_page = re.findall(r'data-art="([a-z-]+)"', page)
        self.assertEqual(sorted(self.tool.ART), sorted(f"{name}.png" for name in on_page))

    def test_index_lists_every_picture_and_no_other(self):
        listed = set(re.findall(r"`([a-z-]+\.(?:png|gif))`", self.index))
        self.assertEqual(set(self.shots.SHOTS) | set(self.tool.ART) | set(self.logo.PNG), listed)

    def test_pieces_are_png_and_stay_light(self):
        total = 0
        for path in ART.iterdir():
            data = path.read_bytes()
            total += len(data)
            with self.subTest(path.name):
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertLess(len(data), 400 * 1024)
        self.assertLess(total, 1024 * 1024)

    def test_readme_pictures_exist_are_indexed_and_have_alt_text(self):
        tags = re.findall(r"<img\b[^>]*>", self.readme)
        self.assertTrue(tags)
        self.assertNotIn("![", self.readme)  # Every picture is an <img>, so this test sees it.
        known = set(self.shots.SHOTS) | set(self.tool.ART) | set(self.logo.PNG)
        for tag in tags:
            src = re.search(r'src="([^"]+)"', tag).group(1)
            with self.subTest(src):
                self.assertTrue(src.startswith("docs/assets/"), "pictures live in docs/assets")
                self.assertTrue((ROOT / src).is_file())
                self.assertIn(Path(src).name, known)
                alt = re.search(r'alt="([^"]*)"', tag)
                self.assertIsNotNone(alt, "say what the picture shows, or alt=\"\" for decoration")
                decoration = Path(src).name == "banner.png" or Path(src).name.startswith("sticker-")
                self.assertEqual(alt.group(1) == "", decoration)

    def test_readme_headings_start_with_their_sticker(self):
        # GitHub builds a heading's anchor from its text. A space after the sticker would lead the anchor with "-".
        for line in self.readme.splitlines():
            if line.startswith("#") and "<img" in line:
                with self.subTest(line[:40]):
                    self.assertRegex(line, r'^#{1,6} <img [^>]*alt="">\S')


if __name__ == "__main__":
    unittest.main()
