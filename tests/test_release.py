import importlib
import json
import sys
import re
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from tools.package_plugin import DATABASE, FILES, PLUGIN_ID, build
from wiki.scripts.build_clean_kb import WIKI_ROOT, build_all
from xiaohui.memory import GroupMemoryStore
from xiaohui.observatory import VERSION
from xiaohui.settings import settings

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_old_settings_survive_grouping_and_can_be_reset(self):
        class Config(dict):
            def save_config(self):
                self.saved = True

        cfg = Config()
        with tempfile.TemporaryDirectory() as temp, zipfile.ZipFile(build(Path(temp))) as archive:
            cfg.schema = json.loads(archive.read(f"{PLUGIN_ID}/_conf_schema.json"))
        for key, spec in cfg.schema.items():
            if spec["type"] == "object":
                cfg[key] = {name: item["default"] for name, item in spec["items"].items()}
                self.assertTrue(all(item.get("hint") for item in spec["items"].values()))
            else:
                cfg[key] = spec["default"]
        old = dict(initiative=95, followup_seconds=180, review_groups=["one"],
                   chime_provider_id="separate", chime_hourly_limit=0, enable_review=True)
        old.update(tavern_provider_id="local/rp", tavern_novel_dir="my-library")
        cfg.update(old)
        flat = settings(cfg)
        self.assertEqual(cfg["tavern"]["tavern_provider_id"], "local/rp")
        self.assertEqual(cfg["tavern"]["tavern_novel_dir"], "my-library")
        self.assertEqual(cfg["tavern"]["tavern_readers"], [])
        self.assertTrue(cfg.saved)
        self.assertEqual(settings(cfg), flat)
        self.assertTrue(flat["grouped_settings"])
        self.assertEqual(settings({"extras": {"initiative": 1}, "initiative": 95})["initiative"], 95)
        self.assertEqual(cfg["chime"]["initiative"], 95)
        self.assertEqual(cfg["review"]["review_groups"], ["one"])
        self.assertTrue(all(flat[name] == value for name, value in old.items()))
        cfg["chime"]["initiative"] = 60
        cfg["review"]["enable_review"] = False
        self.assertEqual(settings(cfg)["initiative"], 60)
        self.assertFalse(cfg["enable_review"])
        self.assertEqual(settings(old), old)

    def test_bundled_extension_registration_and_allowlist(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(sys.modules):
            dest = Path(temp)
            root = dest / PLUGIN_ID
            for name in FILES:
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            folder = root / "extensions" / "extra"
            folder.mkdir(parents=True)
            manifest = folder / "manifest.json"
            meta = {"title": "测试页", "subtitle": "Extra", "python": ["helper.py"]}
            manifest.write_text(json.dumps(meta), encoding="utf8")
            (folder / "config.json").write_text('{"extra_flag":{"type":"bool","default":false}}', "utf8")
            (folder / "module.py").write_text("from .helper import Extension", "utf8")
            (folder / "helper.py").write_text("class Extension:\n    def __init__(self, plugin): self.plugin = plugin\n", "utf8")
            (folder / "page.js").write_text("window.StarboardPages = {extra: function () {}}", "utf8")
            (folder / "local.json").write_text("[]", "utf8")
            with zipfile.ZipFile(build(dest / "custom", root)) as archive:
                self.assertNotIn(f"{PLUGIN_ID}/extensions/extra/local.json", archive.namelist())
                self.assertIn("extra_flag", json.loads(archive.read(f"{PLUGIN_ID}/_conf_schema.json")))
                self.assertIn(b"StarboardPages = {extra", archive.read(f"{PLUGIN_ID}/views/starboard/index.html"))
                archive.extractall(dest / "installed")
            installed = dest / "installed" / PLUGIN_ID
            installed.rename(installed.with_name("example_package"))
            with patch.object(sys, "path", [str(installed.parent), *sys.path]):
                loader = importlib.import_module("example_package.xiaohui.extensions")
                page, module = loader.load_extensions(self)["extra"]
                self.assertEqual(page["title"], "测试页")
                self.assertIs(module.plugin, self)
                (installed.parent / "example_package/extensions/index.json").write_text("[]", "utf8")
                self.assertEqual(loader.load_extensions(self), {})
            for invalid in ["../main.py", "local.json"]:
                manifest.write_text(json.dumps({**meta, "python": [invalid]}), "utf8")
                with self.assertRaises(ValueError):
                    build(dest / "invalid", root)

    def test_rebuild_matches_bundled_database(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            result = build_all(WIKI_ROOT / "raw", folder, WIKI_ROOT / "notes.json")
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
                self.assertEqual(z.read(f"{PLUGIN_ID}/logo.png"), (ROOT / "logo.png").read_bytes())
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
                        "xiaohui/status.py",
                        DATABASE,
                        "LICENSE",
                        "NOTICE.md",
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


class ConsistencyTests(unittest.TestCase):
    """The version is written once, and one thing has one name (docs/glossary.md)."""

    RETIRED = (
        "Startboard",
        "观测台",
        "核心引擎",
        "日常水群态",
        "日常搭话",
        "卡丘设定态",
        "全能星绘助手",
        "星绘全能助手",
        "全能顾问",
        "助手态",
    )

    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_version_comes_from_metadata(self):
        version = re.search(
            r"^version:[ \t]+(v\d+\.\d+\.\d+)", self.read("metadata.yaml"), re.M
        )[1]
        self.assertEqual(VERSION, version)
        code = [ROOT / "main.py", *(ROOT / "xiaohui").glob("*.py"), *(ROOT / "views").rglob("*.*")]
        for path in code:
            if path.suffix in {".py", ".js", ".html", ".css"}:
                self.assertNotIn(version, path.read_text(encoding="utf-8"), path.name)
        home, guide = self.read("README.md"), self.read("docs/usage.md")
        self.assertIn(f"当前版本 **{version}**", home)
        for text in (home, guide):
            packages = set(re.findall(rf"{PLUGIN_ID}-(v[\d.]+)-rp\.zip", text))
            self.assertEqual(packages, {version})
        released = re.search(r"^## (v\d+\.\d+\.\d+)", self.read("CHANGELOG.md"), re.M)[1]
        self.assertEqual(released, version)

    def test_retired_names_stay_retired(self):
        names = ["README.md", "CONTRIBUTING.md", "metadata.yaml", "_conf_schema.json", "main.py"]
        for folder, pattern in (("docs", "*.md"), ("design/site", "*.*"), ("xiaohui", "*.py"), ("views", "*.*"), ("tools", "*.py")):
            names += [str(p.relative_to(ROOT)) for p in (ROOT / folder).rglob(pattern)]
        for name in names:
            if Path(name).name == "glossary.md" or Path(name).suffix == ".svg":
                continue
            text = self.read(name)
            for word in self.RETIRED:
                self.assertNotIn(word, text, f"{name} 用了旧叫法「{word}」，见 docs/glossary.md")

    def test_a_changed_manual_has_the_site_published_again(self):
        manual, site = (self.read(f".github/workflows/{name}.yml") for name in ("manual", "pages"))
        self.assertIn("branches: [rp]", manual)
        guide = re.search(r"paths: \[(.+)\]", manual)[1]
        self.assertTrue((ROOT / guide).is_file())
        self.assertIn(f"FETCH_HEAD:{guide} ", site)
        self.assertIn("gh workflow run pages.yml --ref main ", manual)
        self.assertIn("\n  workflow_dispatch:\n", site)

    def test_guide_repeats_the_settings_form(self):
        """docs/usage.md lists every setting under the title and hint the form shows."""
        guide = self.read("docs/usage.md").partition("## 插件配置参考\n")[2]
        for group, section in json.loads(self.read("_conf_schema.json")).items():
            if section["type"] != "object":  # flat keys of older versions, kept for migration
                continue
            head = f"### {section['description']} · `{group}`\n\n{section['hint']}\n"
            self.assertIn(head, guide, f"docs/usage.md 的「{group}」一组和配置页写的不一样")
            for key, item in section["items"].items():
                row = re.search(rf"^\| .+ \| `{key}` \| .+ \|$", guide, re.M)
                self.assertIsNotNone(row, f"docs/usage.md 里没有 {key}")
                for text in (f"| {item['description']} | `{key}` |", item["hint"]):
                    self.assertIn(text, row[0], f"docs/usage.md 的 {key} 和配置页写的不一样")
