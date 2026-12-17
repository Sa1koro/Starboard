import json
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

from tools.package_plugin import DATABASE, PLUGIN_ID, build
from wiki.scripts.build_clean_kb import WIKI_ROOT, build_all
from xiaohui.memory import GroupMemoryStore

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_rebuild_matches_bundled_database(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            result = build_all(WIKI_ROOT / "klbq", folder, WIKI_ROOT / "notes.json")
            self.assertGreater(result["kept_pages"], 0)
            with (
                closing(
                    sqlite3.connect((ROOT / DATABASE).as_uri() + "?mode=ro", uri=True)
                ) as stored,
                closing(sqlite3.connect(folder / "strinova_lore.sqlite3")) as rebuilt,
            ):
                for table in ("lore_chunks", "lore_fts", "entity_aliases"):
                    sql = f"SELECT * FROM {table} ORDER BY rowid"
                    self.assertEqual(
                        stored.execute(sql).fetchall(),
                        rebuilt.execute(sql).fetchall(),
                        table,
                    )

    def test_incomplete_source_leaves_existing_database_intact(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            target = path / "strinova_lore.sqlite3"
            target.write_bytes(b"previous")
            (path / "index.json").write_text(
                json.dumps(
                    {
                        "page_count": 1,
                        "pages": [{"title": "test", "file": "pages/missing.md"}],
                    }
                ),
                encoding="utf8",
            )
            with self.assertRaises(ValueError):
                build_all(path, path, WIKI_ROOT / "notes.json")
            self.assertEqual(target.read_bytes(), b"previous")

    def test_seed_is_private_to_runtime_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            seed = [
                {
                    "umo": "test:group:one",
                    "sender_id": "u1",
                    "nickname": "Alice",
                    "notes": "test",
                }
            ]
            (folder / "seed_profiles.json").write_text(
                json.dumps(seed), encoding="utf8"
            )
            store = GroupMemoryStore(folder / "memory.sqlite3")
            self.assertEqual(store.stats("test:group:one")["profiles"], 1)
            self.assertEqual(store.stats("test:group:two")["profiles"], 0)

    def test_release_is_standalone_and_excludes_local_data(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp)
            archive = build(dest)
            with zipfile.ZipFile(archive) as z:
                names = {p.removeprefix(PLUGIN_ID + "/") for p in z.namelist()}
                self.assertTrue(
                    {
                        "main.py",
                        "metadata.yaml",
                        "_conf_schema.json",
                        "persona.json",
                        "xiaohui/compat.py",
                        "xiaohui/attention.py",
                        "xiaohui/planner.py",
                        "xiaohui/vision.py",
                        "xiaohui/passive.py",
                        "views/observatory/index.html",
                        "views/observatory/icon.svg",
                        "views/observatory/app.js",
                        "views/observatory/style.css",
                        "xiaohui/router.py",
                        DATABASE,
                    }
                    <= names
                )
                self.assertTrue(
                    all(p.startswith(PLUGIN_ID + "/") for p in z.namelist())
                )
                self.assertFalse(
                    any(
                        n.startswith(("wiki/", "tests/", "docs/", "tools/"))
                        for n in names
                    )
                )
                self.assertEqual(
                    {n for n in names if n.startswith("data/")}, {DATABASE}
                )
                z.extractall(dest)
            root = dest / PLUGIN_ID
            (root / "data" / "seed_profiles.json").write_text("[]", encoding="utf8")
            (root / "xiaohui" / "local.py").write_text("# local", encoding="utf8")
            self.assertEqual(
                archive.read_bytes(), build(dest / "second", root).read_bytes()
            )
