"""Retake the Starboard panel's screenshots and animations for the docs.

The pictures come from the local preview (tools/panel_preview.py): the shipped page
and the plugin's real handlers over an invented evening, so nothing from a live
group can end up in them. A headless Chrome or Edge is driven over the DevTools
protocol. For a minute the script is a reviewer: it scores a few replies, opens a
record, replays its route, and takes a picture after each move.

    python tools/panel_shots.py --bridge <AstrBot>/astrbot/dashboard/plugin_page_bridge.js
    python tools/panel_shots.py --bridge ... --only home,atlas

The pictures land in docs/assets/panel/; docs/assets/README.md says what each one is
for. Needs Chrome or Edge. With ffmpeg on the path the stills are brought down to 256
colours and the animations are made; without it the stills stay as the browser wrote
them and the animations are skipped. Standard library only.

The page moves a little when it is used: blocks come in, numbers count up, the step
that is still on its way sways. For the stills it is told to keep still (data-still
on its root), so that a picture is the same every time; only the replay is filmed
with the motion on.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import panel_preview as preview  # noqa: E402

OUT = ROOT / "docs" / "assets" / "panel"
BROWSERS = (
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Google/Chrome/Application/chrome.exe",
    "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
    "C:/Program Files/Microsoft/Edge/Application/msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
)


# ───────── the browser ─────────


class Wire:
    """As much of a WebSocket client as the DevTools port needs."""

    def __init__(self, port: int, path: str):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=90)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(
            f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode()
        )
        self.file = self.sock.makefile("rb")
        status = self.file.readline()
        if b" 101 " not in status:
            raise RuntimeError(f"DevTools refused the connection: {status!r}")
        while self.file.readline() not in (b"\r\n", b""):
            pass

    def _frame(self, opcode: int, data: bytes) -> None:
        size, mask = len(data), os.urandom(4)
        head = bytearray([0x80 | opcode])
        if size < 126:
            head.append(0x80 | size)
        elif size < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", size)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", size)
        self.sock.sendall(bytes(head) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, size: int) -> bytes:
        data = self.file.read(size)
        if len(data) != size:
            raise ConnectionError("the browser closed the connection")
        return data

    def send(self, text: str) -> None:
        self._frame(0x1, text.encode())

    def recv(self) -> str:
        parts = []
        while True:
            first, second = self._read(2)
            size = second & 0x7F
            if size == 126:
                (size,) = struct.unpack(">H", self._read(2))
            elif size == 127:
                (size,) = struct.unpack(">Q", self._read(8))
            data = self._read(size)
            opcode = first & 0x0F
            if opcode == 0x8:
                raise ConnectionError("the browser closed the connection")
            if opcode == 0x9:
                self._frame(0xA, data)
            elif opcode in (0x0, 0x1, 0x2):
                parts.append(data)
                if first & 0x80:
                    return b"".join(parts).decode()


class Chrome:
    """A headless browser with a throwaway profile, and its DevTools connection."""

    def __init__(self, exe: str, scale: float = 1):
        self.profile = tempfile.mkdtemp(prefix="starboard-shots-")
        self.proc = subprocess.Popen(
            [
                exe,
                "--headless=new",
                # Sharper pictures have to be asked for here. A scale set through DevTools does not
                # reach a sandboxed frame in its own process: the page comes out at half the size.
                f"--force-device-scale-factor={scale:g}",
                "--remote-debugging-port=0",
                f"--user-data-dir={self.profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-extensions",
                "--hide-scrollbars",
                "--mute-audio",
                "--force-color-profile=srgb",
                "about:blank",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.sent = 0
        self.contexts: dict[tuple[str, int], dict] = {}  # (session, context id) -> auxData
        self.fresh: list[str] = []  # frame sessions that still need Runtime.enable
        self.wire = None
        try:
            port_file, deadline = Path(self.profile) / "DevToolsActivePort", time.monotonic() + 30
            while True:
                lines = port_file.read_text().split() if port_file.exists() else []
                if len(lines) >= 2:
                    break
                if time.monotonic() > deadline or self.proc.poll() is not None:
                    raise RuntimeError("the browser did not open its DevTools port")
                time.sleep(0.1)
            self.wire = Wire(int(lines[0]), lines[1])
        except BaseException:
            self.close()
            raise

    def call(self, method: str, params: dict | None = None, session: str | None = None) -> dict:
        self.sent += 1
        message = {"id": self.sent, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.wire.send(json.dumps(message))
        while True:
            got = json.loads(self.wire.recv())
            if got.get("id") == self.sent:
                if "error" in got:
                    raise RuntimeError(f"{method}: {got['error'].get('message')}")
                return got.get("result", {})
            if "method" in got:
                self.heard(got["method"], got.get("params", {}), got.get("sessionId", ""))

    def heard(self, method: str, params: dict, session: str) -> None:
        if method == "Target.attachedToTarget":
            self.fresh.append(params["sessionId"])
        elif method == "Target.detachedFromTarget":
            gone = params.get("sessionId")
            self.contexts = {key: aux for key, aux in self.contexts.items() if key[0] != gone}
        elif method == "Runtime.executionContextCreated":
            context = params["context"]
            self.contexts[(session, context["id"])] = context.get("auxData") or {}
        elif method == "Runtime.executionContextDestroyed":
            self.contexts.pop((session, params["executionContextId"]), None)
        elif method == "Runtime.executionContextsCleared":
            self.contexts = {key: aux for key, aux in self.contexts.items() if key[0] != session}

    def settle(self) -> None:
        """A sandboxed frame may live in its own process: listen to it as well."""
        while self.fresh:
            self.call("Runtime.enable", session=self.fresh.pop())

    def close(self) -> None:
        try:
            if self.wire:
                self.call("Browser.close")
        except Exception:  # noqa: BLE001 - it is going away either way.
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)
        for _ in range(20):  # The profile is locked for a moment after the process exits.
            shutil.rmtree(self.profile, ignore_errors=True)
            if not os.path.exists(self.profile):
                break
            time.sleep(0.25)


class Board:
    """One tab showing the preview, and the panel page inside its sandboxed frame."""

    def __init__(self, chrome: Chrome, url: str, width: int, height: int):
        self.chrome = chrome
        target = chrome.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.tab = chrome.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
        chrome.call("Page.enable", session=self.tab)
        chrome.call("Runtime.enable", session=self.tab)
        auto = {"autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True}
        chrome.call("Target.setAutoAttach", auto, self.tab)
        self.resize(width, height)
        chrome.call("Page.navigate", {"url": url}, self.tab)
        self.wait_top('document.readyState === "complete" && !!document.getElementById("bar")')
        # The preview's own toolbar is not part of the panel: the frame gets the whole window.
        self.top('document.getElementById("bar").style.display = "none"')
        self.main = chrome.call("Page.getFrameTree", session=self.tab)["frameTree"]["frame"]["id"]

    def resize(self, width: int, height: int) -> None:
        self.width, self.height = width, height
        metrics = {"width": width, "height": height, "deviceScaleFactor": 0, "mobile": False}
        self.chrome.call("Emulation.setDeviceMetricsOverride", metrics, self.tab)

    def evening(self) -> None:
        """Write the page's clock times as an evening's. See evening_zone()."""
        self.chrome.settle()
        zone = {"timezoneId": evening_zone()}
        for session in {self.tab, *(key[0] for key in self.chrome.contexts)}:  # The frame may have its own.
            self.chrome.call("Emulation.setTimezoneOverride", zone, session)
        self.js('document.getElementById("reload").click()')
        time.sleep(0.5)

    def _value(self, result: dict):
        if "exceptionDetails" in result:
            detail = result["exceptionDetails"]
            raise RuntimeError((detail.get("exception") or {}).get("description") or detail.get("text"))
        return result["result"].get("value")

    def top(self, expression: str):
        """Evaluate in the preview's own page."""
        ask = {"expression": expression, "returnByValue": True, "awaitPromise": True}
        return self._value(self.chrome.call("Runtime.evaluate", ask, self.tab))

    def js(self, expression: str):
        """Evaluate in the panel page, wherever the browser put its frame."""
        deadline = time.monotonic() + 20
        while True:
            self.chrome.settle()
            found = [
                key
                for key, aux in self.chrome.contexts.items()
                if aux.get("isDefault") and aux.get("frameId") and aux.get("frameId") != self.main
            ]
            if found:
                session, context = found[-1]
                ask = {"expression": expression, "contextId": context, "returnByValue": True, "awaitPromise": True}
                try:
                    return self._value(self.chrome.call("Runtime.evaluate", ask, session))
                except RuntimeError as error:
                    if "context" not in str(error).lower() or time.monotonic() > deadline:
                        raise
            elif time.monotonic() > deadline:
                raise RuntimeError("the panel's frame never showed up")
            time.sleep(0.1)
            self.top("0")  # Reads whatever the browser has said in the meantime.

    def wait_top(self, expression: str, seconds: float = 20) -> None:
        deadline = time.monotonic() + seconds
        while not self.top(expression):
            if time.monotonic() > deadline:
                raise RuntimeError(f"gave up waiting for: {expression}")
            time.sleep(0.1)

    def wait(self, expression: str, seconds: float = 20) -> None:
        deadline = time.monotonic() + seconds
        while not self.js(expression):
            if time.monotonic() > deadline:
                raise RuntimeError(f"gave up waiting for: {expression}")
            time.sleep(0.1)

    def png(self, clip: dict | None = None, fast: bool = False) -> bytes:
        ask = {"format": "png", "optimizeForSpeed": fast}
        if clip:
            ask["clip"] = {**clip, "scale": 1}
        return base64.b64decode(self.chrome.call("Page.captureScreenshot", ask, self.tab)["data"])


def find_browser(given: str | None) -> str:
    for name in (given,) if given else BROWSERS:
        path = name if os.path.isfile(name) else shutil.which(name)
        if path:
            return path
    raise SystemExit("No Chrome or Edge found. Pass --browser <path to the executable>.")


def start_preview(bridge: Path, folder: Path):
    """The preview's server on a free port, answering in the background."""
    request = preview.stand_in_host()  # Before the stores are built: their handlers import it.
    server = preview.serve(0, bridge, preview.stage(folder, True), request)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# ───────── what gets shot ─────────

LOOKS = ("paper", "lobby", "tablet")
WINDOW = (1200, 750)
PHONE = (390, 844)
# File name -> what is in the picture. docs/assets/README.md says where each one is used.
SHOTS = {
    "home-paper.png": "the overview page, paper look",
    "home-lobby.png": "the overview page, lobby look",
    "home-tablet.png": "the overview page, tablet look",
    "home-full-paper.png": "the overview page from top to bottom",
    "home-phone-paper.png": "the overview page at a phone's width",
    "looks.gif": "the overview page changing between the three looks",
    "home-dark-paper.png": "the overview page with the lights off, paper look",
    "lights.gif": "the lights going off on the overview page, then the three looks in the dark",
    "patrol-record-paper.png": "one record with its route, paper look",
    "patrol-record-lobby.png": "one record with its route, lobby look",
    "patrol-record-tablet.png": "one record with its route, tablet look",
    "patrol-review-paper.png": "the review form of a record, filled in",
    "patrol-compare-paper.png": "review scores compared by kind, model and prompt version",
    "route-replay.gif": "the route of a message she joined in on, replayed step by step",
    "route-replay.png": "the last picture of that replay, for readers who asked for less motion",
    "chips-members-paper.png": "group members and what she remembers of one",
    "chips-digests-paper.png": "topic digests",
    "chips-glossary-paper.png": "group slang",
    "atlas-entries-paper.png": "the lore library with one entry open",
    "atlas-aliases-paper.png": "the alias table",
    "atlas-probe-paper.png": "which chunks a sentence would bring up",
}
SCENES = ("home", "patrol", "chips", "atlas")

READY = (
    'document.fonts.status === "loaded" && !!document.querySelector("main[data-page]:not([hidden])")'
    ' && !document.querySelector("main[aria-busy]")'
)
DETAIL = '[data-slot="patrol-detail"]'
SHOWN = "守护星芒冷却要多久"  # the record in the stills: called by name, answered from the lore library
REPLAYED = "到底是怎么算的啊"  # the record in the animation: nobody called her, she waited, then answered
# What a reviewer might have made of the evening: a piece of the message, the score for her
# decision, the score for what she wrote, the reply they would rather have had, a note, approved.
SAME = "="  # the reply they want is the one she gave: the form's own "use her words" button
REVIEWS = (
    ("新赛季什么时候开", 2, 0, "新赛季的时间我也没查到，等官方公告吧～", "判断模型额度用完才没接上", True),
    ("又掉分了，今天不打了", 5, 5, SAME, "安慰得刚好，没讲道理", True),
    ("这周末有新活动吗", 5, 4, SAME, "查不到就直说，这点好", True),
    ("看看这把", 5, 4, "", "", False),
    ("所以星绘的盾到底怎么算", 5, 3, "SKIP", "刚答过，没再说一遍是对的", True),
    (SHOWN, 5, 5, SAME, "", True),
    ("笑死，这把又是白给", 5, 0, "", "", False),
    ("明天还要早起，再打一把就睡", 4, 0, "", "", False),
    (REPLAYED, 5, 4, "守护星芒加的是临时护甲，一次 35 点，持续 10 秒～", "答对了，可以再短一点", True),
)

CLICK = """function (selector) {
  var node = document.querySelector(selector);
  if (!node) throw new Error("nothing matches " + selector);
  node.click();
  return true;
}"""
MEMBER = """function (name) {
  var cards = Array.prototype.slice.call(document.querySelectorAll('[data-slot="chips-list"] .sb-mini'));
  var card = cards.filter(function (one) { return one.querySelector("b").textContent === name; })[0];
  if (!card) throw new Error("nobody here is called " + name);
  card.click();
  return true;
}"""
TYPE = """function (selector, text) {
  var node = document.querySelector(selector);
  if (!node) throw new Error("nothing matches " + selector);
  node.value = text;
  node.dispatchEvent(new Event("input", { bubbles: true }));
  return true;
}"""
OPEN_ROW = """function (piece) {
  var rows = document.querySelectorAll('[data-slot="patrol-list"] .sb-row[data-id]');
  // A message that came with a picture is listed by what the picture shows, not by its words.
  var only = rows.length === 1 && document.querySelector('[data-slot="patrol-q"]').value === piece;
  for (var i = 0; i < rows.length; i++) {
    if (!only && rows[i].textContent.indexOf(piece) < 0) continue;
    rows[i].querySelector("a").click();
    return true;
  }
  return false;
}"""
SHOWS = """function (piece) {
  var said = document.querySelector('[data-slot="patrol-detail"] .sb-msg p');
  return !!said && said.textContent.indexOf(piece) >= 0 && !!document.querySelector('[data-slot="patrol-detail"] form');
}"""
FILL = """function (decision, reply, preferred, note, approved) {
  var form = document.querySelector('[data-slot="patrol-detail"] form'), fields = form.elements;
  function score(name, value) {
    var radio = form.querySelector('input[name="' + name + '"][value="' + value + '"]');
    if (radio && !radio.checked) radio.click();
  }
  score("ds", decision);
  if (fields.rs) score("rs", reply);
  if (preferred === "=") form.querySelector('button[data-fill]:not([data-fill="SKIP"])').click();
  else fields.preferred.value = preferred;
  fields.note.value = note;
  if (fields.approved.checked !== approved) fields.approved.click();
  form.dispatchEvent(new Event("input", { bubbles: true }));
  form.requestSubmit();
  return true;
}"""
SAVED = """function () {
  var said = document.querySelector('[data-slot="patrol-detail"] .pg-saved');
  return said ? [said.textContent, said.className] : ["", ""];
}"""
BOX = """function (first, last, pad) {
  var a = document.querySelector(first), b = last ? document.querySelector(last) : a;
  if (!a || !b) throw new Error("nothing matches " + (a ? last : first));
  var r = a.getBoundingClientRect(), s = b.getBoundingClientRect();
  var x = Math.max(0, Math.floor(Math.min(r.left, s.left) - pad));
  var y = Math.max(0, Math.floor(Math.min(r.top, s.top) - pad));
  var right = Math.ceil(Math.max(r.right, s.right) + pad), bottom = Math.ceil(Math.max(r.bottom, s.bottom) + pad);
  return { x: x, y: y, width: right - x, height: bottom - y };
}"""
FOLD = """function (selector) {
  var open = document.querySelectorAll(selector + " details[open]");
  for (var i = 0; i < open.length; i++) open[i].querySelector("summary").click();
  return open.length;
}"""
TO_TOP = """function (selector, gap) {
  var node = document.querySelector(selector);
  if (!node) throw new Error("nothing matches " + selector);
  node.style.scrollMarginTop = gap + "px";
  node.scrollIntoView({ block: "start" });
  return true;
}"""


def evening_zone(utc_hour: int | None = None, hour: int = 22) -> str:
    """The time zone in which it is ten in the evening right now.

    The invented chat is an evening's worth and ends at the present moment. The page
    writes its clock times in the browser's zone, so this keeps them in the evening
    whenever the pictures are taken.
    """
    east = (hour - (time.gmtime().tm_hour if utc_hour is None else utc_hour)) % 24
    east = east - 24 if east > 14 else east
    return "Etc/GMT" + (f"{'-' if east > 0 else '+'}{abs(east)}" if east else "")  # Etc/GMT-8 is eight hours east.


class Studio:
    """The panel in a tab, the moves a visitor makes on it, and the camera."""

    def __init__(self, board: Board, out: Path, ffmpeg: str | None):
        self.board, self.out, self.ffmpeg = board, out, ffmpeg
        self.made: list[str] = []
        self.skipped: list[str] = []

    # ── moves ──

    def do(self, function: str, *args):
        return self.board.js(f"({function})({', '.join(json.dumps(arg, ensure_ascii=False) for arg in args)})")

    def settle(self, pause: float = 0.4) -> None:
        self.board.wait(READY)
        time.sleep(pause)

    def go(self, page: str, tab: str = "") -> None:
        self.do(CLICK, f'[data-nav="{page}"]')
        self.board.wait(f"!!document.querySelector('main[data-page=\"{page}\"]:not([hidden])')")
        self.settle()
        if tab:
            self.do(CLICK, f'[data-tabs="{page}"] [data-tab="{tab}"]')
            self.board.wait(f"!document.querySelector('[data-panel=\"{page}:{tab}\"]').hidden")
            self.settle()

    def calm(self, on: bool) -> None:
        """Tell the page to keep still (no entrance, no counting, nothing swaying), or let it move again."""
        root = "document.documentElement"
        self.board.js(f'{root}.setAttribute("data-still", ""); 1' if on else f'{root}.removeAttribute("data-still"); 1')

    def lamp(self, off: bool) -> None:
        """Lights off or on, with the switch in the header."""
        want = "dark" if off else "light"
        if self.board.js('document.documentElement.getAttribute("data-shade")') != want:
            self.do(CLICK, "[data-flip-shade]")
        self.board.wait(f'document.documentElement.getAttribute("data-shade") === "{want}"')
        self.settle(0.6)

    def look(self, name: str) -> None:
        self.do(CLICK, f'[data-set-look="{name}"]')
        self.board.wait(f'document.documentElement.getAttribute("data-look") === "{name}"')
        self.settle(0.6)

    def search(self, text: str) -> None:
        self.do(TYPE, '[data-slot="patrol-q"]', text)
        time.sleep(0.35)  # The box waits 200 ms after the last key before it asks.
        self.settle(0.1)

    def find(self, piece: str) -> None:
        """Bring one record up by a piece of its text, the way a reviewer would search for it."""
        self.search(piece)
        self.open(piece)

    def open(self, piece: str) -> None:
        if not self.do(OPEN_ROW, piece):
            raise RuntimeError(f"no record in the list says: {piece}")
        self.board.wait(f"({SHOWS})({json.dumps(piece, ensure_ascii=False)})")
        self.settle(0.2)

    def review(self, piece: str, decision: int, reply: int, preferred: str, note: str, approved: bool) -> None:
        self.find(piece)
        self.do(FILL, decision, reply, preferred, note, approved)
        deadline = time.monotonic() + 15
        while True:
            text, kind = self.do(SAVED)
            if text == "已保存":
                break
            if "is-fault" in kind or time.monotonic() > deadline:
                raise RuntimeError(f"the review of「{piece}」was not saved: {text or 'no answer'}")
            time.sleep(0.1)
        self.settle(0.2)

    # ── the camera ──

    def keep(self, name: str, data: bytes) -> None:
        """Write a still. With ffmpeg it is brought down to 256 colours: half the weight, no visible change."""
        path = self.out / name
        path.write_bytes(data)
        if self.ffmpeg:
            with tempfile.TemporaryDirectory() as temp:
                raw = Path(temp) / "raw.png"
                raw.write_bytes(data)
                draw = "split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=dither=none"
                self.run(name, "-i", str(raw), "-filter_complex", draw, "-frames:v", "1", "-update", "1", str(path))
        self.made.append(name)

    def run(self, name: str, *args: str) -> None:
        done = subprocess.run(
            [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True
        )
        if done.returncode:
            raise RuntimeError(f"ffmpeg could not write {name}: {done.stderr.strip()[-600:]}")

    def still(self, name: str, first: str = "", last: str = "", pad: int = 0) -> bytes:
        """The window as it is, or the part of the page between two elements."""
        assert name in SHOTS, name
        if not first:
            data = self.board.png()
        else:
            width, height = self.board.width, self.board.height
            self.unfold()
            data = self.board.png(self.do(BOX, first, last, pad))
            self.board.resize(width, height)
            self.settle(0.3)
        self.keep(name, data)
        return data

    def unfold(self, at_most: int = 0) -> None:
        """Make the window as tall as the page, so that all of it is on screen and nothing else is."""
        self.board.resize(self.board.width, 320)  # A page is at least as tall as its window: measure in a short one.
        self.settle(0.3)
        height = int(self.board.js("Math.ceil(document.documentElement.scrollHeight)"))
        self.board.resize(self.board.width, min(height, at_most) if at_most else height)
        self.settle(0.4)

    def full(self, name: str, at_most: int = 0) -> None:
        """The page from the top: all of it, or as much as fits in so many pixels."""
        assert name in SHOTS, name
        width, height = self.board.width, self.board.height
        self.unfold(at_most)
        self.keep(name, self.board.png())
        self.board.resize(width, height)
        self.settle(0.3)

    def below(self, selector: str, height: int) -> None:
        """Scroll past the page's header, so that a window of this height starts at an element."""
        self.board.resize(self.board.width, height)
        self.do(TO_TOP, selector, 14)
        self.settle(0.3)

    def animate(self, name: str, frames: list[tuple[bytes, float]], width: int, palette: str) -> None:
        """Frames with the seconds each one stays, written as a GIF that loops."""
        assert name in SHOTS, name
        if not self.ffmpeg:
            self.skipped.append(name)
            return
        with tempfile.TemporaryDirectory() as temp:
            lines = ["ffconcat version 1.0"]
            for index, (data, seconds) in enumerate(frames):
                (Path(temp) / f"{index:04}.png").write_bytes(data)
                lines += [f"file {index:04}.png", f"duration {seconds:.3f}"]
            lines.append(f"file {len(frames) - 1:04}.png")  # The last duration only counts if a file follows it.
            (Path(temp) / "frames.txt").write_text("\n".join(lines), encoding="utf8")
            draw = (
                f"scale={width}:-1:flags=lanczos,split[a][b];[a]palettegen={palette}[p];"
                "[b][p]paletteuse=dither=none:diff_mode=rectangle"
            )
            source = ("-f", "concat", "-safe", "0", "-i", str(Path(temp) / "frames.txt"))
            self.run(name, *source, "-filter_complex", draw, "-fps_mode", "vfr", "-loop", "0", str(self.out / name))
        self.made.append(name)

    def freeze(self, name: str, film: str) -> None:
        """The last picture of an animation as a still of the same size: a page shows it to readers who asked for less motion."""
        assert name in SHOTS, name
        if not self.ffmpeg or film in self.skipped:
            self.skipped.append(name)
            return
        with tempfile.TemporaryDirectory() as temp:
            last = Path(temp) / "last.png"
            # Each picture is written over the one before it, so the file ends up holding the last one.
            self.run(name, "-i", str(self.out / film), "-fps_mode", "passthrough", "-update", "1", str(last))
            self.keep(name, last.read_bytes())

    def film(self, clip: dict, start, over, lead: float = 0.7, tail: float = 1.6, longest: float = 14) -> list:
        """Take pictures as fast as they come while something plays; equal neighbours become one."""
        taken: list[tuple[float, bytes]] = []

        def roll(seconds: float, until=None) -> None:
            end = time.monotonic() + seconds
            while time.monotonic() < end and not (until and until()):
                taken.append((time.monotonic(), self.board.png(clip, fast=True)))

        roll(lead)
        start()
        roll(1.0)
        roll(longest, over)
        roll(0.3)
        frames: list[list] = []
        for index, (at, data) in enumerate(taken):
            seconds = (taken[index + 1][0] - at) if index + 1 < len(taken) else tail
            if frames and frames[-1][0] == data:
                frames[-1][1] += seconds
            else:
                frames.append([data, seconds])
        frames[-1][1] = max(frames[-1][1], tail)
        return [(data, seconds) for data, seconds in frames]

    # ── the scenes ──

    def home(self) -> None:
        self.go("home")
        stills = []
        for name in LOOKS:
            self.look(name)
            stills.append((self.still(f"home-{name}.png"), 1.7))
        # The README shows the paper still just above this loop, so the loop opens on another look.
        self.animate("looks.gif", stills[1:] + stills[:1], self.board.width, "stats_mode=full")
        # The same screen with the lights off. The loop opens on the lit paper look, so the lights are seen going off.
        self.look("paper")
        self.lamp(True)
        dark = [(stills[0][0], 1.2), (self.still("home-dark-paper.png"), 1.7)]
        for name in LOOKS[1:]:
            self.look(name)
            dark.append((self.board.png(), 1.7))
        self.animate("lights.gif", dark, self.board.width, "stats_mode=full")
        self.look("paper")
        self.lamp(False)
        self.full("home-full-paper.png")
        self.board.resize(*PHONE)
        self.settle(0.6)
        self.still("home-phone-paper.png")
        self.board.resize(*WINDOW)
        self.settle(0.6)

    def patrol(self) -> None:
        self.go("patrol", "records")
        for line in REVIEWS:
            self.review(*line)
        self.still("patrol-review-paper.png", f"{DETAIL} section:last-of-type", pad=14)
        self.search("")
        self.open(SHOWN)
        for name in LOOKS:
            self.look(name)
            self.below('[data-tabs="patrol"]', 860)
            self.still(f"patrol-record-{name}.png")
        self.look("paper")
        self.board.resize(*WINDOW)
        self.go("patrol", "compare")
        self.full("patrol-compare-paper.png", WINDOW[1])

        self.go("patrol", "records")
        self.find(REPLAYED)
        self.do(FOLD, DETAIL)  # Each step keeps its one-line summary; the details would not fit.
        self.below(f"{DETAIL} section", 900)
        clip = self.do(BOX, f"{DETAIL} section", f"{DETAIL} section:nth-of-type(2)", 12)
        if clip["y"] + clip["height"] > self.board.height:
            raise RuntimeError("the route and its steps no longer fit in the window that is filmed")
        button = f"{DETAIL} .sb-sec-aside button"
        self.calm(False)  # The replay is the one thing that is filmed moving.
        frames = self.film(
            clip,
            start=lambda: self.do(CLICK, button),
            over=lambda: self.board.js(f"document.querySelector('{button}').textContent === '回放'"),
        )
        self.calm(True)
        self.animate("route-replay.gif", frames, 900, "max_colors=96:stats_mode=diff")
        self.freeze("route-replay.png", "route-replay.gif")
        self.search("")
        self.board.resize(*WINDOW)
        self.settle()

    def chips(self) -> None:
        for tab in ("members", "digests", "glossary"):
            self.go("chips", tab)
            if tab == "members":  # The one she remembers something of every kind about.
                self.do(MEMBER, "白给大师")
                self.settle()
            self.full(f"chips-{tab}-paper.png", WINDOW[1])

    def atlas(self) -> None:
        self.go("atlas", "entries")
        self.below('[data-tabs="atlas"]', 900)  # Far enough down to show the entries her entry links to.
        self.still("atlas-entries-paper.png")
        self.board.resize(*WINDOW)
        for tab in ("aliases", "probe"):
            self.go("atlas", tab)
            self.full(f"atlas-{tab}-paper.png", WINDOW[1])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bridge", help="AstrBot's astrbot/dashboard/plugin_page_bridge.js")
    parser.add_argument("--out", type=Path, default=OUT, help="where the pictures go (default: docs/assets/panel)")
    parser.add_argument("--only", default="", help=f"comma-separated scenes to retake: {', '.join(SCENES)}")
    parser.add_argument("--scale", type=float, default=2, help="device pixels per CSS pixel (default: 2)")
    parser.add_argument("--browser", help="path to Chrome or Edge")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="path to ffmpeg; without it the animations are skipped")
    args = parser.parse_args()
    scenes = [name.strip() for name in args.only.split(",") if name.strip()] or list(SCENES)
    if unknown := [name for name in scenes if name not in SCENES]:
        parser.error(f"no such scene: {', '.join(unknown)}")
    bridge = preview.find_bridge(args.bridge)
    browser = find_browser(args.browser)
    args.out.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        server = start_preview(bridge, Path(temp))
        chrome = Chrome(browser, args.scale)
        try:
            board = Board(chrome, f"http://127.0.0.1:{server.server_address[1]}/", *WINDOW)
            board.wait(READY)
            board.evening()
            studio = Studio(board, args.out, shutil.which(args.ffmpeg))
            studio.calm(True)
            for name in SCENES:
                if name in scenes:
                    getattr(studio, name)()
        finally:
            chrome.close()
            server.shutdown()
            server.server_close()

    for name in studio.made:
        print(f"{(args.out / name).stat().st_size / 1024:8.0f} KB  {name}")
    if studio.skipped:
        print("ffmpeg was not found, so these were left as they were: " + ", ".join(studio.skipped))


if __name__ == "__main__":
    main()
