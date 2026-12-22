"""Write the logo's files from its one drawing, design/logo/index.html.

That page keeps every shape as an SVG symbol. From it this script

  - writes the stand-alone SVG files: the sidebar icon and the three marks,
  - puts the stickers into the design system's paper look, as data URLs,
  - has a headless Chrome or Edge take each block marked data-out="name" as a PNG of
    exactly the size it is used at: the plugin's logo.png, the avatar, the site icons,
    the share card, and the overview picture in docs/brand.md.

    python tools/logo_export.py           everything
    python tools/logo_export.py --text    the SVG files and the stylesheet only, no browser
    python tools/logo_export.py --check   name the text outputs that are out of date, write nothing

When it has changed the stylesheet, run design/system/bundle.py next. docs/brand.md says
what each mark is for and docs/assets/README.md lists the files. The pictures need Chrome
or Edge. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PAGE = ROOT / "design" / "logo" / "index.html"
PAPER = ROOT / "design" / "system" / "theme-paper.css"
BRAND = ROOT / "docs" / "assets" / "brand"
NOTE = "<!-- 由 tools/logo_export.py 从 design/logo/index.html 生成，不要手改 -->"

# Stand-alone SVG file -> the symbol on the page it is a copy of.
SVG = {
    ROOT / "views" / "starboard" / "icon.svg": "ic-board",  # AstrBot shows it at 18 px in its sidebar.
    BRAND / "icon.svg": "ic-board",
    BRAND / "mark-board.svg": "stk-board",
    BRAND / "mark-first-star.svg": "stk-first-star",
    BRAND / "mark-scope.svg": "stk-scope",
}
# Custom property of the paper look -> the symbol it draws.
CSS = {
    "--pp-st-star": "stk-star",
    "--pp-st-star-o": "stk-star-o",
    "--pp-st-board": "stk-board",
    "--pp-st-first-star": "stk-first-star",
    "--pp-st-scope": "stk-scope",
}
# PNG file -> (folder, block on the page, width, height, device pixels per CSS pixel).
PNG = {
    "logo.png": (ROOT, "logo", 256, 256, 1),  # AstrBot looks for this name in the plugin's root.
    "avatar.png": (BRAND, "avatar", 512, 512, 1),
    "touch-icon.png": (BRAND, "touch-icon", 180, 180, 1),
    "favicon.png": (BRAND, "favicon", 32, 32, 1),
    "social-preview.png": (BRAND, "social-preview", 1280, 640, 1),
    "family.png": (BRAND, "family", 1680, 600, 2),
}
READY = "document.readyState === 'complete' && document.fonts.status === 'loaded'"


# ───────── the shapes, as text ─────────


def shapes() -> dict[str, ET.Element]:
    """Every drawing on the page that has an id."""
    block = re.search(r"<svg\b[^>]*>\s*<defs>.*?</defs>\s*</svg>", PAGE.read_text(encoding="utf8"), re.S)
    if not block:
        raise SystemExit(f"{PAGE.name} has no <svg><defs> block to read the shapes from")
    return {el.get("id"): el for el in ET.fromstring(block[0]).iter() if el.get("id")}


def _attrs(pairs: dict[str, str]) -> str:
    return "".join(f' {key}="{value}"' for key, value in pairs.items())


def _write(el: ET.Element, ids: dict[str, ET.Element]) -> str:
    """One element as text, with every <use> replaced by what it points at."""
    attrs = {key: value for key, value in el.attrib.items() if key != "id"}
    if el.tag != "use":
        inner = "".join(_write(child, ids) for child in el)
        return f"<{el.tag}{_attrs(attrs)}>{inner}</{el.tag}>" if inner else f"<{el.tag}{_attrs(attrs)}/>"
    target = ids[attrs.pop("href").lstrip("#")]
    own = {key: value for key, value in target.attrib.items() if key != "id"}
    inner = "".join(_write(child, ids) for child in target)
    if target.tag == "symbol":  # A symbol brings its own viewport.
        box = {key: attrs.pop(key) for key in ("x", "y", "width", "height") if key in attrs}
        nested = f"<svg{_attrs({**box, 'viewBox': own['viewBox']})}>{inner}</svg>"
        return f"<g{_attrs(attrs)}>{nested}</g>" if attrs else nested
    if "transform" in attrs and "transform" in own:
        own["transform"] = f"{attrs['transform']} {own['transform']}"
    merged = {**attrs, **own}  # What the shape says about itself wins over what its user says.
    if target.tag != "g":
        return f"<{target.tag}{_attrs(merged)}/>"
    return f"<g{_attrs(merged)}>{inner}</g>" if merged else inner


def drawing(name: str, ids: dict[str, ET.Element] | None = None, note: bool = False) -> str:
    """A symbol as an SVG document of its own."""
    ids = ids or shapes()
    symbol = ids[name]
    parts = [_write(child, ids) for child in symbol]
    head = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{symbol.get("viewBox")}">'
    if not note:
        return head + "".join(parts) + "</svg>"
    return "\n  ".join([head, NOTE, *parts]) + "\n</svg>\n"


def data_url(svg: str) -> str:
    """The way the stylesheets already write their small pictures."""
    return "data:image/svg+xml," + svg.replace('"', "'").replace("%", "%25").replace("<", "%3C").replace(">", "%3E").replace("#", "%23")


def paper_css(css: str, ids: dict[str, ET.Element]) -> str:
    for prop, name in CSS.items():
        css, count = re.subn(
            rf'(?m)^(\s*{re.escape(prop)}:)url\("[^"]*"\);',
            lambda found: f'{found[1]}url("{data_url(drawing(name, ids))}");',
            css,
        )
        if count != 1:
            raise SystemExit(f"{PAPER.name} should set {prop} exactly once, on a line of its own")
    return css


def outputs() -> dict[Path, str]:
    """Every text file this script writes, and what should be in it now."""
    ids = shapes()
    out = {path: drawing(name, ids, note=True) for path, name in SVG.items()}
    out[PAPER] = paper_css(PAPER.read_text(encoding="utf8").replace("\r\n", "\n"), ids)
    return out


def stale() -> list[Path]:
    """The text outputs that no longer match the page. Line endings do not count."""
    return [
        path
        for path, text in outputs().items()
        if not path.is_file() or path.read_text(encoding="utf8").replace("\r\n", "\n") != text
    ]


# ───────── the pictures ─────────


def pictures(wanted: list[str], browser: str | None) -> None:
    sys.path.insert(0, str(HERE))
    import doc_art as art  # noqa: E402  (brings panel_shots with it)

    exe = art.shots.find_browser(browser)
    for scale in sorted({PNG[name][4] for name in wanted}):
        chrome = art.shots.Chrome(exe, scale)
        try:
            sheet = art.Sheet(chrome, PAGE.as_uri(), ready=READY, width=1400)
            boxes = sheet.boxes("data-out")
            if set(boxes) != {block for _, block, *_ in PNG.values()}:
                raise SystemExit(f"{PAGE.name} and PNG disagree: {sorted(set(boxes) ^ {b for _, b, *_ in PNG.values()})}")
            for name in wanted:
                folder, block, width, height, its_scale = PNG[name]
                if its_scale != scale:
                    continue
                data = sheet.png(boxes[block])
                if struct.unpack(">II", data[16:24]) != (width, height):
                    raise SystemExit(f"{name} came out {struct.unpack('>II', data[16:24])}, not {(width, height)}")
                folder.mkdir(parents=True, exist_ok=True)
                (folder / name).write_bytes(data)
                print(f"{len(data) / 1024:8.0f} KB  {(folder / name).relative_to(ROOT).as_posix()}")
        finally:
            chrome.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="name the text outputs that are out of date, write nothing")
    parser.add_argument("--text", action="store_true", help="write the SVG files and the stylesheet, skip the pictures")
    parser.add_argument("--only", default="", help="comma-separated pictures to retake, without .png")
    parser.add_argument("--browser", help="path to Chrome or Edge")
    args = parser.parse_args()
    wanted = [name.strip() + ".png" for name in args.only.split(",") if name.strip()] or list(PNG)
    if unknown := [name for name in wanted if name not in PNG]:
        parser.error(f"no such picture: {', '.join(unknown)}")

    if args.check:
        old = stale()
        for path in old:
            print(f"out of date: {path.relative_to(ROOT).as_posix()}")
        raise SystemExit(1 if old else 0)
    for path, text in outputs().items():
        changed = not path.is_file() or path.read_text(encoding="utf8").replace("\r\n", "\n") != text
        if changed:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf8", newline="\n")
        print(f"{'written ' if changed else 'current '} {path.relative_to(ROOT).as_posix()}")
    if not args.text:
        pictures(wanted, args.browser)


if __name__ == "__main__":
    main()
