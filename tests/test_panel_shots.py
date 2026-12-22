"""The pictures in docs/assets/panel: the tool's list, the files and the index agree."""

import importlib.util
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "docs" / "assets" / "panel"


def load_tool():
    spec = importlib.util.spec_from_file_location("panel_shots", ROOT / "tools" / "panel_shots.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class PanelShots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tool = load_tool()
        cls.index = (ROOT / "docs" / "assets" / "README.md").read_text(encoding="utf8")

    def test_files_are_the_ones_the_tool_takes(self):
        self.assertEqual(sorted(self.tool.SHOTS), sorted(path.name for path in PANEL.iterdir()))

    def test_index_lists_every_picture(self):
        # tests/test_doc_art.py checks that the index names nothing else.
        listed = set(re.findall(r"`([a-z-]+\.(?:png|gif))`", self.index))
        self.assertLessEqual(set(self.tool.SHOTS), listed)

    def test_pictures_are_what_their_names_say_and_stay_light(self):
        total = 0
        for path in PANEL.iterdir():
            data = path.read_bytes()
            total += len(data)
            with self.subTest(path.name):
                magic = b"GIF89a" if path.suffix == ".gif" else b"\x89PNG\r\n\x1a\n"
                self.assertTrue(data.startswith(magic))
                self.assertLess(len(data), 700 * 1024)
        self.assertLess(total, 5 * 1024 * 1024)

    def test_every_scene_can_be_asked_for(self):
        for scene in self.tool.SCENES:
            self.assertTrue(callable(getattr(self.tool.Studio, scene)), scene)
            self.assertTrue(any(name.startswith(scene) for name in self.tool.SHOTS), scene)

    def test_evening_zone_reads_ten_at_night_at_any_hour(self):
        for utc_hour in range(24):
            zone = self.tool.evening_zone(utc_hour)
            match = re.fullmatch(r"Etc/GMT(?:([+-])(\d{1,2}))?", zone)
            self.assertIsNotNone(match, zone)
            east = 0 if not match.group(1) else int(match.group(2)) * (1 if match.group(1) == "-" else -1)
            self.assertTrue(-12 <= east <= 14, zone)
            self.assertEqual((utc_hour + east) % 24, 22, zone)


if __name__ == "__main__":
    unittest.main()
