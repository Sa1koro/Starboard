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
    "xiaohui/compat.py",
    "xiaohui/followup.py",
    "xiaohui/lore_db.py",
    "xiaohui/memory.py",
    "xiaohui/novels.py",
    "xiaohui/observatory.py",
    "xiaohui/panel.py",
    "xiaohui/trace.py",
    "xiaohui/participation.py",
    "xiaohui/passive.py",
    "xiaohui/pictures.py",
    "xiaohui/planner.py",
    "xiaohui/prompt.py",
    "xiaohui/retrieval.py",
    "xiaohui/review.py",
    "xiaohui/review_hooks.py",
    "views/observatory/review.js",
    "xiaohui/router.py",
    "xiaohui/social.py",
    "xiaohui/status.py",
    "xiaohui/tavern.py",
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


def build(output: Path, root: Path = ROOT) -> Path:
    root = root.resolve()
    version = validate(root)
    output.mkdir(parents=True, exist_ok=True)
    dest = output / f"{PLUGIN_ID}-{version}.zip"
    with tempfile.TemporaryDirectory(dir=output) as work:
        archive = Path(work) / dest.name
        with zipfile.ZipFile(archive, "w") as z:
            for name in FILES:
                data = (root / name).read_bytes()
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
