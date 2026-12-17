import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from wiki.scripts.build_clean_kb import BUNDLED_DATABASE, RAW_DIR
from wiki.scripts.export_readable import (
    OVERVIEW,
    READABLE_DIR,
    SKIPPED,
    export,
    render_text,
)

CHUNK_RE = re.compile(r"^#### 片段 (\d+) · (\d+) 字\n\n(.*?)(?=^#### 片段 |^## |\Z)", re.M | re.S)
LINK_RE = re.compile(r"\]\((\S+?\.\w+)\)")


def read_folder(folder: Path) -> dict[str, str]:
    return {
        p.relative_to(folder).as_posix(): p.read_text(encoding="utf8") for p in folder.rglob("*.md")
    }


class ReadableCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = read_folder(READABLE_DIR)
        with closing(sqlite3.connect(BUNDLED_DATABASE.as_uri() + "?mode=ro", uri=True)) as conn:
            cls.chunks = dict(conn.execute("SELECT id, content FROM lore_chunks"))

    def test_copy_is_current(self):
        with tempfile.TemporaryDirectory() as temp:
            fresh = export(BUNDLED_DATABASE, RAW_DIR, Path(temp) / "readable")
        changed = sorted(
            name
            for name in fresh.keys() | self.files.keys()
            if fresh.get(name) != self.files.get(name)
        )
        self.assertEqual(changed, [], "Run python wiki/scripts/export_readable.py")

    def test_every_chunk_appears_once_with_its_own_text(self):
        shown = [m for text in self.files.values() for m in CHUNK_RE.findall(text)]
        self.assertEqual(sorted(int(m[0]) for m in shown), sorted(self.chunks))
        for number, length, text in shown:
            content = self.chunks[int(number)]
            with self.subTest(chunk=number):
                self.assertEqual(int(length), len(content))
                self.assertEqual(
                    [x.rstrip() for x in text.replace("\\*", "*").split("\n") if x],
                    [x for x in content.split("\n")[1:] if x],
                )

    def test_every_snapshot_page_is_exported_or_listed_as_skipped(self):
        index = json.loads((RAW_DIR / "index.json").read_text(encoding="utf8"))
        exported = {Path(name).name for name in self.files if "/" in name}
        skipped = {Path(x).name for x in LINK_RE.findall(self.files[SKIPPED]) if "/raw/" in x}
        self.assertFalse(exported & skipped)
        self.assertEqual(
            exported | skipped, {Path(p["file"]).name.replace("`", "%60") for p in index["pages"]}
        )

    def test_links_lead_to_files(self):
        for name, text in self.files.items():
            for target in LINK_RE.findall(text):
                path = (READABLE_DIR / name).parent / target.replace("%60", "`")
                self.assertTrue(path.is_file(), f"{name}: {target}")


class ExportTests(unittest.TestCase):
    def test_line_breaks_survive_markdown(self):
        body = "**EP1：开端**\n星绘：早。\n心夏：早。\n- 一\n- 二\n伤害*0.75*1\n---\n尾"
        self.assertEqual(
            render_text(body),
            "**EP1：开端**\n\n星绘：早。  \n心夏：早。\n\n- 一\n- 二\n\n伤害\\*0.75\\*1\n\n---\n\n尾",
        )

    def test_stale_pages_go_and_other_folders_stay_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "readable"
            export(BUNDLED_DATABASE, RAW_DIR, output)
            stale = output / "角色" / "旧角色.md"
            stale.write_text("旧", encoding="utf8")
            export(BUNDLED_DATABASE, RAW_DIR, output)
            self.assertFalse(stale.exists())

            (output / OVERVIEW).unlink()
            stale.write_text("别人的笔记", encoding="utf8")
            with self.assertRaises(ValueError):
                export(BUNDLED_DATABASE, RAW_DIR, output)
            self.assertTrue(stale.exists())


if __name__ == "__main__":
    unittest.main()
