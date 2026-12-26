"""Package the AstrBot runtime from a fixed list, independent of the checkout name."""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ID = "astrbot_plugin_xiaohui_core"
DATABASE = "data/strinova_lore.sqlite3"
FILES = (
    "__init__.py",
    "main.py",
    "_conf_schema.json",
    "metadata.yaml",
    "persona.json",
    "caption_prompt.txt",
    # The plugin's icon on AstrBot's cards. Drawn in design/logo/, written by tools/logo_export.py.
    "logo.png",
    DATABASE,
    "xiaohui/__init__.py",
    "xiaohui/attention.py",
    "xiaohui/capabilities.py",
    "xiaohui/chime.py",
    "xiaohui/compat.py",
    "xiaohui/extensions.py",
    "xiaohui/followup.py",
    "xiaohui/lore_db.py",
    "xiaohui/memory.py",
    "xiaohui/observatory.py",
    "xiaohui/panel.py",
    "xiaohui/trace.py",
    "xiaohui/participation.py",
    "xiaohui/passive.py",
    "xiaohui/pictures.py",
    "xiaohui/planner.py",
    "xiaohui/prompt.py",
    "xiaohui/qq_reply.py",
    "xiaohui/questions.py",
    "xiaohui/retrieval.py",
    "xiaohui/review.py",
    "xiaohui/review_hooks.py",
    "views/observatory/review.js",
    "xiaohui/router.py",
    "xiaohui/social.py",
    "xiaohui/settings.py",
    "xiaohui/share.py",
    "xiaohui/status.py",
    "xiaohui/vision.py",
    "views/observatory/index.html",
    "views/observatory/style.css",
    "views/observatory/app.js",
    "views/observatory/icon.svg",
    # Generated from design/ by design/system/bundle.py; tests check it is current.
    "views/starboard/index.html",
    "views/starboard/icon.svg",
    # AGPL text, and the CC BY-NC-SA notice for the bundled lore database.
    "LICENSE",
    "NOTICE.md",
)


def validate(root: Path) -> str:
    for name in FILES:
        path = root / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Missing or linked release file: {name}")
        if path.suffix == ".py":
            compile(path.read_bytes(), name, "exec")
        elif path.suffix == ".json":
            json.loads(path.read_text(encoding="utf-8"))
    metadata = (root / "metadata.yaml").read_text(encoding="utf-8")
    if not re.search(rf"^name:[ \t]+{PLUGIN_ID}[ \t]*$", metadata, re.MULTILINE):
        raise ValueError("Unexpected plugin name in metadata.yaml")
    version = re.search(r"^version:[ \t]+(v\d+\.\d+\.\d+)[ \t]*$", metadata, re.MULTILINE)
    if not version:
        raise ValueError("Expected version: vX.Y.Z in metadata.yaml")
    with closing(
        sqlite3.connect((root / DATABASE).as_uri() + "?mode=ro", uri=True)
    ) as db:
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Unreadable knowledge base")
        tables = {
            r[0]
            for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"lore_chunks", "lore_fts", "entity_aliases"} <= tables or tables & {
            "group_messages",
            "group_digests",
            "member_profiles",
        }:
            raise ValueError(
                "Expected a lore-only database, never a runtime memory database"
            )
        for table in ("lore_chunks", "entity_aliases"):
            if db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is None:
                raise ValueError(f"Empty {table}")
    return version[1]


def extension_files(root: Path):
    """Only declared code, settings, panel renderer and optional guide may enter a release."""
    files = {}
    scripts = []
    pages = []
    schema = json.loads((root / "_conf_schema.json").read_text("utf8"))
    for manifest in sorted((root / "extensions").glob("*/manifest.json")):
        folder = manifest.parent
        name = folder.name
        if not re.fullmatch("[a-z][a-z0-9_]{0,39}", name) or manifest.resolve() != manifest:
            raise ValueError("Invalid extension path")
        meta = json.loads(manifest.read_text("utf8"))
        if name in {"home", "patrol", "chips", "atlas", "constructor"} or not all(
            isinstance(meta.get(key), str) and meta[key].strip() for key in ("title", "subtitle")
        ):
            raise ValueError(f"Invalid page: {name}")
        pages.append({"id": name, "title": meta["title"], "subtitle": meta["subtitle"]})
        modules = meta.get("python", [])
        if not isinstance(modules, list) or not all(
            isinstance(item, str) and re.fullmatch(r"[a-z_][a-z0-9_]*\.py", item)
            for item in modules
        ):
            raise ValueError(f"Expected Python module names: {name}")
        assets = ["manifest.json", "config.json", "module.py", "page.js", *modules]
        if meta.get("guide") is True:
            assets.append("guide.html")
        for asset in assets:
            file = folder / asset
            if not file.is_file() or file.resolve() != file:
                raise ValueError(f"Invalid extension file: {asset}")
            data = file.read_bytes().replace(b"\r\n", b"\n")
            if file.suffix == ".py":
                compile(data, asset, "exec")
            elif asset == "page.js":
                if b"</script" in data.lower():
                    raise ValueError("Inline scripts must not contain closing script tags")
                scripts.append(data)
            elif asset == "config.json":
                addition = json.loads(data)
                if any(k in schema and schema[k] != v for k, v in addition.items()):
                    raise ValueError(f"Conflicting settings: {name}")
                schema.update(addition)
            files[file.relative_to(root).as_posix()] = data
    files["extensions/index.json"] = json.dumps(pages, ensure_ascii=False).encode()
    if scripts:
        path = "views/starboard/index.html"
        html = (root / path).read_bytes().replace(b"\r\n", b"\n")
        marker = b"<!-- starboard-extensions -->"
        if marker in html:
            files[path] = html.replace(marker, b"\n".join(b"<script>\n" + code + b"\n</script>" for code in scripts))
        elif any(code not in html for code in scripts):
            raise ValueError("Rebuild the Starboard panel before packaging")
        files["_conf_schema.json"] = (json.dumps(schema, ensure_ascii=False, indent=2) + "\n").encode()
    return files


def build(output: Path, root: Path = ROOT) -> Path:
    root = root.resolve()
    version = validate(root)
    additions = extension_files(root)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{PLUGIN_ID}-{version}-rp.zip"
    with tempfile.TemporaryDirectory(dir=output) as work:
        archive = Path(work) / dest.name
        with zipfile.ZipFile(archive, "w") as z:
            for name in [*FILES, *sorted(additions.keys() - set(FILES))]:
                data = additions[name] if name in additions else (root / name).read_bytes()
                if name not in (DATABASE, "logo.png"):
                    data = data.replace(b"\r\n", b"\n")
                # Stable file order, timestamps and permissions across developer machines.
                info = zipfile.ZipInfo(f"{PLUGIN_ID}/{name}")
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(archive) as z:
            if bad := z.testzip():
                raise ValueError(f"Archive CRC error: {bad}")
        archive.replace(dest)
    return dest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "dist", help="Destination directory"
    )
    print(build(parser.parse_args().output))
