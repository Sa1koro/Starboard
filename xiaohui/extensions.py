"""Trusted, bundled add-ons. No discovery in user data or the network."""

import importlib
import json
import re
from pathlib import Path


def load_extensions(plugin):
    result = {}
    root = Path(__file__).resolve().parents[1] / "extensions"
    # A normal package writes an empty list, even over a former custom install.
    index = root / "index.json"
    if not index.is_file():
        return result
    for page in json.loads(index.read_text(encoding="utf8")):
        name = page["id"]
        if not re.fullmatch("[a-z][a-z0-9_]{0,39}", name):
            raise ValueError("Invalid extension name")
        module = importlib.import_module(f"..extensions.{name}.module", __package__)
        result[name] = (page, module.Extension(plugin))
    return result
