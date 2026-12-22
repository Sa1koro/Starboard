"""Draw the banner, the stickers and the chat cards that the README uses.

The pieces are laid out in design/art/index.html from the design system's paper look.
A headless Chrome or Edge opens that page and every block marked data-art="name" is
written to docs/assets/art/name.png, at twice the size it is meant to be shown at,
with whatever is not paper left transparent.

    python tools/doc_art.py
    python tools/doc_art.py --only banner,sticker-star

docs/assets/README.md says what each piece is for. Needs Chrome or Edge. Standard
library only.
"""

from __future__ import annotations

import argparse
import base64
import json
import time
from pathlib import Path

import panel_shots as shots

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "design" / "art" / "index.html"
OUT = ROOT / "docs" / "assets" / "art"

# File name -> what is in the picture. docs/assets/README.md says where each one is used.
ART = {
    "banner.png": "the page-top banner: the Starboard plate, the plugin's name, and one message on its route",
    "chat-casual.png": "a chat card: small talk, and a follow-up without calling her again",
    "chat-lore.png": "a chat card: a question about the game, answered from the lore library",
    "chat-assistant.png": "a chat card: a serious question, answered conclusion first",
    "sticker-star.png": "the star sticker",
    "sticker-moon.png": "the moon sticker",
    "sticker-board.png": "the Starboard sticker",
    "sticker-chip.png": "the memory chip sticker",
    "sticker-bubble.png": "the speech bubble sticker",
    "sticker-plane.png": "the paper plane sticker",
    "sticker-first-star.png": "the first star sticker: a folded paper star held by a strip of tape",
    "sticker-scope.png": "the telescope sticker",
}

READY = "document.readyState === 'complete' && !!window.Starboard && document.fonts.status === 'loaded'"
BOXES = """JSON.stringify([].map.call(document.querySelectorAll("[%s]"), function (el) {
  var r = el.getBoundingClientRect();
  return { name: el.getAttribute("%s"), x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height };
}))"""


class Sheet:
    """One tab showing a page of drawings: the art page, or the logo's (tools/logo_export.py)."""

    def __init__(self, chrome: shots.Chrome, url: str, ready: str = READY, width: int = 1000):
        self.chrome = chrome
        target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.tab = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        chrome.call("Page.enable", session=self.tab)
        metrics = {"width": width, "height": 900, "deviceScaleFactor": 0, "mobile": False}
        chrome.call("Emulation.setDeviceMetricsOverride", metrics, self.tab)
        clear = {"color": {"r": 0, "g": 0, "b": 0, "a": 0}}  # Nothing behind the paper.
        chrome.call("Emulation.setDefaultBackgroundColorOverride", clear, self.tab)
        chrome.call("Page.navigate", {"url": url}, self.tab)
        deadline = time.monotonic() + 20
        while not self.js(ready):
            if time.monotonic() > deadline:
                raise RuntimeError("the page of drawings did not finish loading")
            time.sleep(0.1)
        time.sleep(0.3)  # The route's string is drawn a frame after the fonts arrive.

    def js(self, expression: str):
        ask = {"expression": expression, "returnByValue": True, "awaitPromise": True}
        result = self.chrome.call("Runtime.evaluate", ask, self.tab)
        if "exceptionDetails" in result:
            detail = result["exceptionDetails"]
            raise RuntimeError((detail.get("exception") or {}).get("description") or detail.get("text"))
        return result["result"].get("value")

    def boxes(self, mark: str = "data-art") -> dict[str, dict]:
        """Where each block carrying this attribute sits, by the name the attribute gives it."""
        return {box.pop("name"): box for box in json.loads(self.js(BOXES % (mark, mark)))}

    def png(self, clip: dict) -> bytes:
        ask = {"format": "png", "clip": {**clip, "scale": 1}, "captureBeyondViewport": True}
        return base64.b64decode(self.chrome.call("Page.captureScreenshot", ask, self.tab)["data"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=OUT, help="where the pictures go (default: docs/assets/art)")
    parser.add_argument("--only", default="", help="comma-separated pieces to redraw, without .png")
    parser.add_argument("--scale", type=float, default=2, help="device pixels per CSS pixel (default: 2)")
    parser.add_argument("--browser", help="path to Chrome or Edge")
    args = parser.parse_args()
    wanted = [name.strip() + ".png" for name in args.only.split(",") if name.strip()] or list(ART)
    if unknown := [name for name in wanted if name not in ART]:
        parser.error(f"no such piece: {', '.join(unknown)}")
    args.out.mkdir(parents=True, exist_ok=True)

    chrome = shots.Chrome(shots.find_browser(args.browser), args.scale)
    try:
        sheet = Sheet(chrome, PAGE.as_uri())
        boxes = sheet.boxes()
        if set(boxes) != {name[:-4] for name in ART}:
            raise SystemExit(f"design/art/index.html and ART disagree: {sorted(set(boxes) ^ {n[:-4] for n in ART})}")
        for name in wanted:
            (args.out / name).write_bytes(sheet.png(boxes[name[:-4]]))
            print(f"{(args.out / name).stat().st_size / 1024:8.0f} KB  {name}")
    finally:
        chrome.close()


if __name__ == "__main__":
    main()
