"""Open the Starboard panel in a browser without a running AstrBot.

What you see is the shipped views/starboard/index.html, inside the same sandboxed
iframe the dashboard uses, talking through AstrBot's own bridge script to the
plugin's real handlers: Panel, the review journal, group memory and the lore
library. Only the host around them is stood in for. The chat is invented and lives
in a temporary folder that is removed on exit, so this is also where screenshots
for the docs come from.

    python tools/panel_preview.py --bridge <AstrBot>/astrbot/dashboard/plugin_page_bridge.js

The bridge script is found on its own where the astrbot package is installed.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import json
import random
import re
import sys
import tempfile
import threading
import time
import types
from collections import Counter, defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from xiaohui.chime import PendingChime  # noqa: E402
from xiaohui.followup import ReplyWindow, select_window  # noqa: E402
from xiaohui.lore_db import StrinovaLoreDB  # noqa: E402
from xiaohui.memory import GroupMemoryStore  # noqa: E402
from xiaohui.observatory import PLUGIN, REASON, STAGE, Observatory  # noqa: E402
from xiaohui.panel import Panel  # noqa: E402
from xiaohui.planner import ANGLES  # noqa: E402
from xiaohui.review_hooks import Journal  # noqa: E402
from xiaohui.social import LAUGH, compact, topic  # noqa: E402
from xiaohui.trace import KEY, mark  # noqa: E402

BRIDGE_URL = "/api/plugin/page/bridge-sdk.js"
# The names the providers report, and the longer ids the host files them under.
MAIN, LITE = "claude-sonnet-5-5", "claude-haiku-5-5"
MAIN_ID, LITE_ID, RELAY_ID = f"anthropic/{MAIN}", f"anthropic/{LITE}", f"relay/shared-pool/anthropic/{LITE}"
WINDOW, TURNS = 90, 3  # Seconds, and lines of hers, an exchange stays open for.
OVERTAKEN = ("superseded", "withdrawn")  # The group moved on while she waited or wrote.
# Stretches of the evening, in seconds ago, that are written out line by line: no random chatter in them.
TOLD_IN_FULL = ((5990, 5550), (5300, 5140), (4320, 4150), (3080, 3000))
HOME = "aiocqhttp:GroupMessage:900000288"  # reviewed: records, impressions, digests
SIDE = "aiocqhttp:GroupMessage:900000071"  # not reviewed: counters only
MEMBERS = {
    "阿橘": "20001",
    "白给大师": "20002",
    "咸鱼翻身": "20003",
    "不吃香菜": "20004",
    "夜猫子七号": "20005",
    "路过的鸽子": "20006",
    "今天也没上分": "20007",
    "拉面不要葱": "20008",
}
SMALL_TALK = (
    "哈哈哈哈",
    "确实",
    "笑死",
    "[动画表情]",
    "这把打得太憋屈了",
    "等我五分钟，马上来",
    "有人吃夜宵吗",
    "刚下班，累",
    "这图也太真实了",
    "明天再说吧",
    "谁还在线",
    "我先去洗个澡",
)


# ───────── the host, as far as a view can tell ─────────


def host_page(html: str, theme: str, bridge: str = "") -> str:
    """AstrBot's plugin_page_service: stamp the theme on the page, then add the bridge script.

    Given the bridge's text, the script goes into the page itself instead of being
    linked, for browsers that keep a sandboxed frame off the network.
    """

    def stamp(found: re.Match) -> str:
        attrs = re.sub(r'\s+data-theme\s*=\s*["\'][^"\']*["\']', "", found[1] or "", flags=re.I)
        return f'<html{attrs} data-theme="{theme}">'

    html = re.sub(r"<html(\b[^>]*)>", stamp, html, count=1, flags=re.I)
    html = re.sub(r'<meta\s[^>]*name\s*=\s*["\']color-scheme["\'][^>]*>', "", html, flags=re.I)
    head = re.search(r"<head\b[^>]*>", html, re.I)
    html = html.replace(head[0], f'{head[0]}<meta name="color-scheme" content="{theme}">', 1)
    tag = f"<script>\n{bridge}\n</script>" if bridge else f'<script src="{BRIDGE_URL}"></script>'
    return html.replace("</body>", f"{tag}</body>", 1)


# What AstrBot sends with a view and with the bridge script. The sandboxed page has no
# origin of its own, so without the two cross-origin lines its browser refuses the script.
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Resource-Policy": "cross-origin",
    "Access-Control-Allow-Origin": "*",
    "X-Frame-Options": "SAMEORIGIN",
    "Content-Security-Policy": "frame-ancestors 'self'; object-src 'none'; base-uri 'self'",
}

# The dashboard's PluginViewFrame.vue, reduced to what a standalone page uses.
SHELL = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>星空板 · 本地预览</title><link rel="icon" href="data:,">
<style>
  html,body{height:100%;margin:0}
  body{display:flex;flex-direction:column;font:13px/1.5 system-ui,sans-serif;background:#e9eaee;color:#222}
  body.dark{background:#17181c;color:#ddd}
  form{display:flex;flex-wrap:wrap;gap:6px 18px;align-items:center;padding:7px 14px;border-bottom:1px solid #8884}
  form b{margin-right:auto}
  form output{opacity:.7}
  form i{flex-basis:100%;color:#a33}
  body.dark form i{color:#f99}
  select{font:inherit}
  iframe{flex:1;min-height:0;width:100%;border:0;background:transparent;align-self:center}
</style></head>
<body>
<form id="bar">
  <b>本地预览：聊天内容是编的，宿主是替身，页面和后端是真的</b>
  <output id="wire"></output>
  <label>后台账号 <select name="user"><option value="alice">alice（复盘账号）</option><option value="bob">bob（没有权限）</option></select></label>
  <label>宿主主题 <select name="theme"><option value="light">浅色</option><option value="dark">深色</option></select></label>
  <label>宽度 <select name="width"><option value="">跟随窗口</option><option>1280</option><option>820</option><option>390</option></select></label>
  <label>接口延迟 <select name="delay"><option value="0">不加</option><option value="700">0.7 秒</option><option value="3000">3 秒</option></select></label>
  <label>载入 <select name="via"><option value="src">按地址，和面板一样</option><option value="inline">整页内嵌</option></select></label>
  <i id="note" hidden>这个浏览器不让沙盒里的页面自己联网，已经改成整页内嵌。页面拿到的权限和面板里一样，只是不走地址。</i>
</form>
<iframe id="view" title="星空板" referrerpolicy="no-referrer" sandbox="allow-scripts allow-forms allow-downloads"></iframe>
<script>
const CHANNEL = "astrbot-plugin-page", PLUGIN = __PLUGIN__;
const bar = document.getElementById("bar"), frame = document.getElementById("view"), wire = document.getElementById("wire");
let frameOrigin = null, heard = false, patience = 0, held = "", answered = 0;
const dark = () => bar.theme.value === "dark";
function post(payload) {
  const target = typeof frameOrigin === "string" && frameOrigin !== "null" ? frameOrigin : "*";
  frame.contentWindow.postMessage({ channel: CHANNEL, ...payload }, target);
}
function sendContext() {
  post({ kind: "context", context: {
    pluginName: PLUGIN, displayName: "Starboard", pageName: "starboard", pageTitle: "星空板",
    locale: "zh-CN", i18n: {}, target: "plugin_page", sessionId: null, isDark: dark(), themeColors: {},
  } });
}
function reply(requestId, ok, payload) {
  post({ kind: "response", requestId, ok, ...(ok ? { data: payload } : { error: payload }) });
  wire.textContent = "桥接：已连上，应答 " + ++answered + " 次";
}
async function call(message) {
  const { requestId, action } = message;
  try {
    if (action !== "api:get" && action !== "api:post") throw new Error("预览里没有接这个能力：" + action);
    const get = action === "api:get";
    const query = get ? "?" + new URLSearchParams(message.params || {}) : "";
    const path = "/api/v1/plugins/extensions/" + encodeURIComponent(PLUGIN) + "/" + message.endpoint.replace(/^\\/+/, "");
    const response = await fetch(path + query, {
      method: get ? "GET" : "POST",
      headers: { "Content-Type": "application/json", "X-Preview-User": bar.user.value, "X-Preview-Delay": bar.delay.value },
      body: get ? undefined : JSON.stringify(message.body || {}),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok) throw new Error(data?.message || data?.error || "Request failed with status code " + response.status);
    if (data?.status === "error") throw new Error(data.message || "Plugin request failed.");
    reply(requestId, true, data?.data ?? data);
  } catch (error) {
    reply(requestId, false, error.message || "Plugin bridge request failed.");
  }
}
window.addEventListener("message", (event) => {
  if (event.source !== frame.contentWindow) return;
  if (event.origin !== location.origin && event.origin !== "null") return;
  if (frameOrigin && event.origin !== frameOrigin) return;
  frameOrigin = event.origin;
  heard = true;
  const message = event.data;
  if (!message || message.channel !== CHANNEL) return;
  if (message.kind === "ready") { sendContext(); if (!answered) wire.textContent = "桥接：已连上"; }
  if (message.kind === "request") call(message);
});
frame.addEventListener("load", sendContext);
async function load() {
  frameOrigin = null;
  heard = false;
  answered = 0;
  wire.textContent = "桥接：等页面开口";
  clearTimeout(patience);
  document.body.classList.toggle("dark", dark());
  frame.style.colorScheme = bar.theme.value;
  frame.style.maxWidth = bar.width.value ? bar.width.value + "px" : "";
  const url = "/view?theme=" + bar.theme.value + "&t=" + Date.now();
  if (held) URL.revokeObjectURL(held);
  held = "";
  if (bar.via.value === "inline") {
    // Handed over as a blob, not as srcdoc: a srcdoc page resolves its "#..." links
    // against this page's address, and a click would load this shell into the frame.
    const page = await (await fetch(url + "&inline=1")).text();
    held = URL.createObjectURL(new Blob([page], { type: "text/html" }));
    frame.src = held;
    return;
  }
  frame.src = url;
  // The bridge script says "ready" as soon as it runs. Silence means the frame never got it.
  patience = setTimeout(() => {
    if (heard) return;
    bar.via.value = "inline";
    document.getElementById("note").hidden = false;
    load();
  }, 2500);
}
bar.user.addEventListener("change", load);
bar.theme.addEventListener("change", load);
bar.via.addEventListener("change", load);
bar.width.addEventListener("change", () => { frame.style.maxWidth = bar.width.value ? bar.width.value + "px" : ""; });
load();
</script>
</body></html>
"""


class Request(threading.local):
    """astrbot.api.web.request for the thread that is answering."""

    username = ""
    raw = b""

    async def body(self):
        return self.raw

    async def json(self, default=None):
        try:
            return json.loads(self.raw)
        except ValueError:
            return default


def stand_in_host():
    """The two names plugin handlers import from the host."""
    request = Request()
    web = types.ModuleType("astrbot.api.web")
    web.request = request
    web.json_response = lambda data=None, *, status_code=200, headers=None: (data, status_code)
    for name in ("astrbot", "astrbot.api"):
        sys.modules.setdefault(name, types.ModuleType(name))
    sys.modules["astrbot.api.web"] = web
    return request


# ───────── an invented evening in two groups ─────────


class Message:
    """As much of an AstrBot message event as the journal reads."""

    def __init__(self, umo, name, who, text, age, **extra):
        self.unified_msg_origin = umo
        self.message_obj = NS(group_name=name)
        self.is_at_or_wake_command = False
        self.who, self.text = who, text
        self.extra = {"_xh_received": time.monotonic() - age, **extra}

    def get_group_id(self):
        return self.unified_msg_origin.rsplit(":", 1)[-1]

    def get_sender_name(self):
        return self.who

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value


class Evening:
    """Walks made-up messages through the journal and the counters the way the plugin does.

    Every step takes how long ago it happened first, so the whole evening can be
    written down in any order and played back oldest first.
    """

    def __init__(self, plugin):
        self.plugin = plugin
        self.journal = plugin.journal
        self.metrics = plugin.metrics
        self.waiting = {}
        self.windows = []  # Exchanges still open, as participation.py keeps them.
        self.turn = 0

    def count(self, age, umo, stage, reason=""):
        """Metrics.record stamps the present. Move what it just wrote back to when it happened."""
        self.metrics.record(umo, stage, reason)
        group = self.metrics.group(umo)
        then = int(time.time() - age)
        if stage in STAGE:
            group.events[0]["at"] = then
        if stage in ("observed", "posted"):
            group.hours[int(time.time()) // 3600 * 3600][stage] -= 1
            group.hours.setdefault(then // 3600 * 3600, Counter())[stage] += 1

    async def tick(self, age, umo, stage, reason=""):
        self.count(age, umo, stage, reason)

    def goes_on(self, age, who, text):
        """What participation.py notes on a line that goes on from something she said.

        The plugin's own rules pick the exchange, so the evening cannot show what they would not do.
        """
        before, intent = select_window(self.windows, who, text, -age, WINDOW, review=True, turn=self.turn)
        if intent not in ("continue", "review"):
            raise ValueError(f"xiaohui/followup.py does not take this for a follow-up: {text}")
        return {
            "_xh_previous": before,
            "_xh_join": not before.includes(who),
            "_xh_gap": max(0, self.turn - before.turn - 1),
            "_xh_review": intent == "review",
        }

    def answered(self, age, who, text, reply, review_id, before=None):
        """Her line reached the group. The exchange stays open for whoever is in it."""
        self.windows = [w for w in self.windows if w is not before]
        left = before.remaining - 1 if before else TURNS
        if left:
            self.windows.append(ReplyWindow(
                who, "", -age, left, reply.rstrip("。！…~～ ").endswith(("?", "？", "吗", "呢", "么", "嘛")),
                topic(text) or topic(reply), reply=reply, question_text=text, turn=self.turn, review_id=review_id,
                members=(before.members | {before.sender} if before else frozenset()) | {who},
            ))

    async def hear(self, age, who, text, decision, umo=HOME, caption="", image=False, **extra):
        name = "八十八区开黑群" if umo == HOME else ""
        if umo == HOME and not LAUGH.fullmatch(compact(text)):
            self.turn += 1
        if getattr(decision, "action", "") == "followup":
            extra.update(self.goes_on(age, who, text))
        event = Message(umo, name, who, text, age, _xh_decision=decision, **extra)
        self.count(age, umo, "observed")
        if image:
            self.count(age, umo, "vision", "" if caption else "error")
            self.plugin.picture_stats[umo].update(seen=1, **{"caption" if caption else "failed": 1})
        if umo == HOME:
            line = f"[Image: {caption}] {text}" if caption else text
            self.plugin.memory.record_message(umo, MEMBERS.get(who, ""), who, line)
        await self.journal.observe(event, text, "", caption, image)
        return event

    async def idle(self, age, who, text, reason="low_value", umo=HOME):
        """Heard and let go."""
        action = "mute" if reason == "mute" else "listen"
        await self.hear(age, who, text, NS(action=action, reason=reason, delay=0), umo)
        self.count(age, umo, "muted" if reason in ("mute", "quiet") else "skipped", reason)

    async def wants(self, age, key, who, text, cue, score, delay=30, busy=False):
        """Nobody called her, but there is something to say: she waits first."""
        decision = NS(action=cue, reason=cue, delay=delay, score=score, busy=busy)
        self.waiting[key] = await self.hear(age, who, text, decision)
        self.count(age, HOME, "views", cue)

    def drafted(self, event, angle, draft=""):
        event.extra.update(
            _xh_review_system="chime prompt",
            _xh_review_prompt=f"[{event.who}]: {event.text}",
            _xh_review_angle=angle,
            _xh_review_draft=draft,
        )

    def waited(self, event, age, judged=True, fault=""):
        """The seconds she waited and the planner's call, as participation.py marks them."""
        received = time.monotonic() - event.extra["_xh_received"]
        mark(event, "views", round((received - age) * 1000))
        if judged:
            cost = 0 if fault else 290 + len(event.text)
            mark(event, "planner", 2100 if fault else 420, tokens=cost, fault=fault)

    @staticmethod
    def gate(event, news, draft, whole, named):
        """The object she drafts behind, in the state participation.py leaves it.

        news: messages that came in since the one she wants to answer. whole: she got to the
        end of the draft. named: the provider said which model it was.
        """
        gate = event.extra["_xh_gate"] = PendingChime(NS(mid="", captions=()), "")
        gate.distance, gate.draft, gate.complete, gate.model = news, draft, whole, LITE if named else ""
        return gate

    @staticmethod
    def ago(event, key, seconds):
        """The evening runs in an instant. Give one step the seconds it would have taken."""
        event.extra[key] = event.extra.get(key, time.monotonic()) - seconds

    async def drops(self, age, key, why, angle="", draft="", *, news=0, whole=True, named=True, recheck=None):
        """The wait ended without a message: not worth it, overtaken, failed, or too similar."""
        event = self.waiting.pop(key)
        gate = self.gate(event, news, draft, whole, named)
        self.waited(event, age, bool(draft) or why not in OVERTAKEN, "额度用完" if why == "planner_error" else "")
        if why in OVERTAKEN:
            gate.reason = why
            gate.set()
            self.count(age, HOME, "cancelled", why)
        else:
            self.count(age, HOME, "planner", "" if draft or why == "pass" else why)
            event.extra["_xh_review_skip"] = why
            self.count(age, HOME, "repeat" if why == "echo" else "skipped", why)
        if draft:
            self.count(age, HOME, "requests")
            self.drafted(event, ANGLES[angle], draft)
            late = why == "timeout"
            mark(event, "requests", 28000 if late else 1300, tokens=980 if whole else 0, fault="超时" if late else "")
        if recheck:
            mark(event, "recheck", **recheck)
        await self.journal.optional(event, "")

    async def chimes(self, age, key, angle, text, *, news=0, named=True, recheck=None):
        """She joined in on her own."""
        event = self.waiting.pop(key)
        self.gate(event, news, text, True, named)
        if news:  # Others spoke in between, so she quotes the line she is answering.
            event.extra["_xh_quote_target"] = "quoted"
        for stage in ("planner", "requests", "posted"):
            self.count(age, HOME, stage)
        self.drafted(event, ANGLES[angle])
        self.waited(event, age)
        mark(event, "requests", 1150, tokens=3060 + len(text))
        if recheck:
            mark(event, "recheck", **recheck)
        await self.journal.optional(event, text)
        self.ago(event, "_xh_ready", 0.24)
        review_id = self.journal.sent(event, "chime", text)
        self.answered(age, event.who, event.text, text, review_id)
        self.plugin.reply_usage[HOME].update(input_other=930, input_cached=2130, output=len(text))

    async def called(
        self, age, who, text, reply, mode="casual", action="direct", search=None, lore=(),
        usage=(1180, 5200, 60), named=True, **picture,
    ):
        """Someone called her, or went on from something she said: the ordinary reply path."""
        follow = action == "followup"
        extra = {}
        if lore:
            extra.update(_xh_lore_seen=lore, _xh_evidence="预注入")
        if search:
            extra.update(_xh_search_source=search[0], _xh_search_reason=search[1])
            extra["_xh_search_tried"] = (("web_search_tavily", "quota"),)
            self.count(age, HOME, "search", search[1])
            self.plugin.search_stats[HOME].update(attempts=1, **{"hits" if search[1] == "hit" else "miss": 1})
        event = await self.hear(age, who, text, NS(action=action, reason="", delay=0), **extra, **picture)
        self.count(age, HOME, "followups" if follow else "direct")
        self.metrics.mode(HOME, mode)
        if event.extra.get("_xh_review"):  # Not plain from the words alone, so the planner was asked.
            self.count(age, HOME, "planner")
            mark(event, "planner", 430, tokens=226 + len(text), note="接着聊")
        if search:
            mark(event, "search", 2600)
        if "vision" in event.extra.get(KEY, {}):
            mark(event, "vision", 1300)
        request = NS(system_prompt="persona", model=MAIN)
        await self.journal.request(
            event, request, mode, picture.get("caption", ""), "directive", search[2] if search else ""
        )
        if reply is None:  # The model has not answered yet.
            return
        tokens = NS(input_other=usage[0], input_cached=usage[1], output=usage[2])
        said = NS(model=MAIN if named else "")
        answer = NS(is_chunk=False, raw_completion=said, usage=tokens, completion_text=reply)
        self.ago(event, "_xh_asked", 1.2 + len(reply) / 40)
        await self.journal.response(event, answer)
        self.ago(event, "_xh_ready", 0.31)
        review_id = self.journal.sent(event, "followup" if follow else "direct", reply)
        self.plugin.reply_usage[HOME].update(input_other=usage[0], input_cached=usage[1], output=usage[2])
        if action != "hush_reply":
            self.answered(age, who, text, reply, review_id, event.extra.get("_xh_previous"))

    async def unsure(self, age, who, text):
        """It looked like a follow-up, so the planner was asked, and it was not one."""
        event = await self.hear(age, who, text, NS(action="followup", reason="", delay=0))
        self.count(age, HOME, "planner")
        mark(event, "planner", 380, tokens=214)
        self.count(age, HOME, "skipped", "followup_pass")
        await self.journal.write(event, kind="silent", stage="旁听", reason=REASON["followup_pass"])

    async def through(self, age, provider):
        """The host had another provider write what she says unasked."""
        self.plugin.cfg["chime_provider_id"] = provider

    async def relic(self, age, who, text, reply):
        """A record an older version left behind: nothing on the exchange, the timings or the model's origin."""
        if not self.journal.enabled:
            return
        self.journal.store.capture(HOME, HOME.rsplit(":", 1)[-1], "八十八区开黑群", {
            "at": time.time() - age, "nickname": who, "text": text, "reply": reply, "draft": reply,
            "kind": "followup", "stage": "已发送", "reason": "续聊", "mode": "casual", "model": MAIN_ID,
            "decision": {"动作": "followup", "预注入片段数": 0, "输入未缓存": 1150, "输入缓存": 4980, "输出": 17},
            "prompt_version": "v0.5.5 · a81e07c5d2f6",
        })

    async def digests(self, age, text, lines=(), notes=(), glossary=()):
        """What was said since the last time, put away by the store's own digest step.

        lines: said in that stretch as well. The store only learns slang and notes it finds in the batch.
        """
        memory = self.plugin.memory
        for who, line in lines:
            memory.record_message(HOME, MEMBERS[who], who, line)
        batch = memory.fetch_unsummarized_batch(HOME, self.plugin.cfg["digest_batch_size"] + 15)
        facts = [
            {"sender_id": MEMBERS[who], "nickname": who, "kind": kind, "note": note}
            for who, kind, note in notes
        ]
        memory.commit_digest(HOME, batch[-1]["id"], len(batch), text, facts, glossary=list(glossary))
        with memory._connect() as db:  # commit_digest stamps the present.
            db.execute(
                "UPDATE group_digests SET created_at=created_at-? "
                "WHERE id=(SELECT MAX(id) FROM group_digests WHERE umo=?)",
                (age, HOME),
            )
        self.count(age, HOME, "digest_ok")

    async def summoned(self, age, who, text, reply):
        """Called without an @: a ready-made greeting, no model."""
        event = await self.hear(age, who, text, NS(action="summon", reason="", delay=0))
        self.count(age, HOME, "greetings")
        self.journal.sent(event, "direct", reply)

    async def play(self):
        plan = []

        def at(age, step, *args, **kw):
            plan.append((age, step, args, kw))

        rng = random.Random(7)
        names = list(MEMBERS)
        # A day of ordinary chatter she only listened to, thicker towards the evening.
        for _ in range(150):
            reason = rng.choice(("low_value", "low_value", "sticker", "other", "cooldown"))
            age = rng.triangular(900, 20 * 3600, 2400)
            who, text = rng.choice(names), rng.choice(SMALL_TALK)
            if not any(end <= age <= start for start, end in TOLD_IN_FULL):
                at(age, self.idle, who, text, reason)
        for _ in range(37):
            at(rng.uniform(600, 9 * 3600), self.idle, "群友", "", rng.choice(("low_value", "sticker")), SIDE)
        at(5400, self.tick, SIDE, "direct")
        at(2900, self.tick, SIDE, "views", "praise")
        at(2890, self.tick, SIDE, "posted")

        at(13 * 3600, self.summoned, "路过的鸽子", "小绘呢", "嗯，我在。听到前辈在找我，有点开心呢。")
        at(7 * 3600, self.wants, "season", "今天也没上分", "有人知道新赛季什么时候开吗", "unanswered", 0.69, 45)
        at(7 * 3600 - 45, self.drops, "season", "planner_error")
        at(
            6400, self.called, "夜猫子七号", "小绘，我们开语音了，你先安静半小时",
            "好，我先不说话啦，半小时后见～", action="hush_reply", named=False,
        )
        at(6300, self.idle, "夜猫子七号", "这把感觉能赢", "quiet")
        at(
            4500, self.called, "不吃香菜", "小绘，这周末有新活动吗",
            "我去查了一下，只找到上周的公告摘录，没看到这周末有新活动。以游戏里的公告为准哦～",
            mode="assistant", usage=(2380, 5200, 74),
            search=("web_search_bing", "hit", "必应摘录：上周的版本公告提到，周末的双倍活动已经在上周日结束，没有提到这一周的新活动。"),
        )
        # The same three words, "那我呢", and a different end each time. First three she wanted to
        # answer unasked, through a relay that does not always say which model it used.
        at(50 * 3600, self.relic, "白给大师", "那我呢", "你呀，先把昨天欠的那局还上～")
        at(5990, self.through, RELAY_ID)
        at(5960, self.idle, "阿橘", "晚上的车：我、白给、七号、咸鱼", "cooldown")
        at(5932, self.wants, "seat", "今天也没上分", "那我呢", "game", 0.72, 30)
        at(5911, self.idle, "白给大师", "又要被带飞了")
        at(5900, self.idle, "阿橘", "晚上的车有你，第五个就是你", "cooldown")
        at(
            5899, self.drops, "seat", "resolved", "ask", "还有位子的话，问问阿橘能不能带上你？", news=2,
            recheck=dict(ms=640, tokens=356, note="已有回答或前提改变"),
        )
        at(5648, self.idle, "拉面不要葱", "点奶茶，要的报名", "cooldown")
        at(5635, self.idle, "阿橘", "我我我，三分糖")
        at(5600, self.wants, "tea", "夜猫子七号", "那我呢", "unanswered", 0.7, 30)
        at(5577, self.idle, "拉面不要葱", "奶茶半小时就到")
        at(
            5567, self.chimes, "tea", "help", "七号也算上，一共三杯～", news=1, named=False,
            recheck=dict(ms=910, note="复核暂不可用，按本地结果处理", fault="被限流"),
        )
        at(5270, self.idle, "白给大师", "掉了两把，我先躺会儿", "cooldown")
        at(5239, self.idle, "阿橘", "去吧，发车了叫你")
        at(5195, self.wants, "nap", "今天也没上分", "那我呢", "care", 0.61, 30)
        at(5170, self.idle, "不吃香菜", "食堂还有位子吗", "cooldown")
        at(5164, self.idle, "今天也没上分", "算了", "wrap")
        at(5163, self.drops, "nap", "withdrawn", "care", "你也先歇一会儿，下", news=1, whole=False, named=False)
        at(4990, self.through, LITE_ID)
        # Then two talks at once, a dream and tonight's dinner, with people joining either.
        at(
            4300, self.called, "夜猫子七号", "小绘，我昨晚做梦在考场里打排位，帮我推理一下",
            "考场加排位……是有东西要交，又惦记着段位吧？",
        )
        at(4286, self.called, "拉面不要葱", "小绘，晚饭吃什么好", "今天降温，来碗热汤面吧，不放葱～")
        at(4275, self.idle, "阿橘", "考场里打排位，笑不活了", "cooldown")
        for age, who, text, reply in (
            (4262, "夜猫子七号", "你怎么知道我做的梦", "你刚刚自己说的呀～我只是顺着往下猜。"),
            (4248, "咸鱼翻身", "那我呢", "你也做梦啦？先讲讲梦见什么，我才好推。"),
            (4234, "拉面不要葱", "汤面可以，再加个蛋", "两个蛋，安排上～"),
            (4218, "不吃香菜", "我也要一碗，别放香菜", "你那碗不放香菜，我记着呢。"),
            (4199, "夜猫子七号", "那我呢", "你那个呀，是怕交不上卷，又怕掉分～"),
        ):
            at(age, self.called, who, text, reply, action="followup")
        at(4210, self.idle, "白给大师", "她还会解梦啊")
        at(4192, self.idle, "路过的鸽子", "周六那局还差人吗", "cooldown")
        at(4182, self.idle, "阿橘", "满了，我、白给、七号、咸鱼，还有拉面", "cooldown")
        at(4173, self.unsure, "路过的鸽子", "那我呢")
        at(3400, self.wants, "lost", "今天也没上分", "又掉分了，今天不打了", "care", 0.63, 45)
        at(3355, self.chimes, "lost", "care", "辛苦啦，今天先歇一歇。明天手感回来了再打～")
        at(3060, self.wants, "story", "路过的鸽子", "有没有人讲讲新赛季剧情", "unanswered", 0.69, 45)
        at(3015, self.drops, "story", "timeout", "help", "新赛季的剧情我记得一些，先从", whole=False)
        at(2000, self.wants, "shield1", "咸鱼翻身", "有人知道星绘的盾是怎么算的吗", "unanswered", 0.74, 45)
        at(1990, self.drops, "shield1", "superseded")
        at(1860, self.called, "白给大师", "小绘在吗", "在呀～怎么啦？")
        at(
            1830, self.called, "白给大师", "小绘看看这把", "全场最佳诶！今天不白给了嘛～",
            caption="一张结算截图，支援位拿了全场最佳", image=True, usage=(1310, 5200, 52),
        )
        at(1780, self.unsure, "白给大师", "行吧，那我去倒杯水")
        at(1500, self.wants, "shield2", "咸鱼翻身", "星绘的盾到底是怎么算的啊，有人知道吗", "unanswered", 0.78, 45)
        at(1455, self.chimes, "shield2", "help", "守护星芒加的是临时护甲，一次 35 点，持续 10 秒，队友和自己都有～")
        at(1350, self.idle, "阿橘", "原来是护甲，我一直以为是回血", "cooldown")
        at(1100, self.wants, "shield3", "咸鱼翻身", "所以星绘的盾到底怎么算", "unanswered", 0.66)
        at(1070, self.drops, "shield3", "echo", "help", "守护星芒加的是临时护甲，一次 35 点，持续 10 秒～")
        at(760, self.idle, "咸鱼翻身", "@白给大师 你昨天那把是怎么输的", "other")
        at(470, self.idle, "阿橘", "笑死，这把又是白给")
        at(
            330, self.called, "不吃香菜", "小绘，守护星芒冷却要多久",
            "守护星芒的冷却是 25 秒，初始能存 2 个哦。在弦能增幅网络里点了减冷却的那一项，就是 17 秒～",
            mode="lore", lore=(1461, 1464, 1459), usage=(1840, 5200, 63),
        )
        at(280, self.idle, "路过的鸽子", "刚回来，你们打到第几把了", "cooldown")
        at(170, self.wants, "sleep", "白给大师", "明天还要早起，再打一把就睡", "care", 0.52)
        at(140, self.drops, "sleep", "pass")
        at(90, self.idle, "咸鱼翻身", "[动画表情]", "sticker")
        at(60, self.idle, "夜猫子七号", "这图也太真实了")
        # Still on their way when the page opens. Three minutes later the page calls them lost.
        at(25, self.called, "阿橘", "小绘，帮我看看这套配队行不行", None)
        at(8, self.wants, "tonight", "阿橘", "今晚排位有人吗，缺个支援", "game", 0.71)

        # Digests, impressions and group slang, after every thirty messages or so.
        at(9.1 * 3600, self.digests, "上午群里在聊外卖和上班摸鱼，不吃香菜又因为香菜被调侃了一轮。拉面不要葱说周末才有空上线。")
        at(5.1 * 3600, self.digests, "午休时间有人晒了昨晚的战绩。今天也没上分说自己连着输了几把，大家在安慰他。")
        at(
            1.7 * 3600, self.digests,
            "晚上在约排位，阿橘一直缺个支援位。夜猫子七号他们开了语音，让小绘先安静半小时。",
            [("阿橘", "上分车就是周末固定的五人队"), ("不吃香菜", "香菜警告，谁点的外卖"), ("白给大师", "今晚冲段位")],
            [
                ("阿橘", "fact", "常在晚上九点前后组队"),
                ("白给大师", "trend", "这周在冲段位"),
                ("不吃香菜", "joke", "点外卖必备注不要香菜"),
            ],
            [{"term": "上分车", "meaning": "周末固定的五人队"}, {"term": "香菜警告", "meaning": "有人点了带香菜的外卖"}],
        )
        at(
            4170, self.digests,
            "夜猫子七号说昨晚做梦在考场里打排位，小绘帮着推理。拉面不要葱和不吃香菜商量晚饭，都要了汤面。阿橘的车已经坐满。",
            [
                ("阿橘", "九点上分车发车"),
                ("白给大师", "我还是喜欢用星绘"),
                ("咸鱼翻身", "白给就是开局就倒吧"),
                ("今天也没上分", "又输了"),
            ],
            [
                ("阿橘", "fact", "常在晚上九点前后组队"),
                ("白给大师", "preference", "喜欢用星绘"),
                ("咸鱼翻身", "fact", "刚入坑，在研究星绘的技能"),
                ("今天也没上分", "trend", "连着输了几把"),
            ],
            [{"term": "白给", "meaning": "开局就倒"}],
        )
        at(
            260, self.digests,
            "白给大师晒了一张结算截图，支援位拿了全场最佳，接着说了句「这把稳了」就输了。咸鱼翻身问守护星芒怎么算，已经答过是临时护甲。",
            [("阿橘", "他一说这把稳了我就知道要输"), ("夜猫子七号", "这把稳了，然后就输了"), ("白给大师", "这把稳了")],
            [("白给大师", "joke", "说完这把稳了多半要输")],
            [{"term": "这把稳了", "meaning": "多半要输"}],
        )

        for age, step, args, kw in sorted(plan, key=lambda item: -item[0]):
            await step(age, *args, **kw)


def stage(folder: Path, review: bool):
    """A plugin's worth of real stores over made-up data, and the routes it would register."""
    profiles = [
        {"umo": HOME, "sender_id": MEMBERS["白给大师"], "nickname": "白给大师", "notes": "嘴上说要睡，凌晨一点还在排位"},
        {"umo": HOME, "sender_id": MEMBERS["阿橘"], "nickname": "阿橘", "notes": "群里组队的发起人"},
    ]
    (folder / "seed_profiles.json").write_text(json.dumps(profiles, ensure_ascii=False), encoding="utf8")
    cfg = {
        "enable_review": review,
        "review_groups": [HOME.rsplit(":", 1)[-1]],
        "reviewers": ["alice"],
        "enable_group_memory": True,
        "digest_batch_size": 30,
        "smart_participation": True,
        "caption_only": True,
        "planner_mode": "llm",
        "chime_provider_id": LITE_ID,
        "enable_anysearch": True,
        "search_sources": ["web_search_tavily", "web_search_bing", "web_search_anysearch"],
    }
    routes = {}
    settings = {
        "provider_ltm_settings": {"image_caption_provider_id": LITE_ID},
        "provider_settings": {"web_search": True, "websearch_provider": "tavily"},
    }

    async def chat_provider(umo=None):
        return MAIN_ID

    context = NS(
        get_config=lambda umo=None: settings,
        get_current_chat_provider_id=chat_provider,
        get_llm_tool_manager=lambda: NS(get_func=lambda name: NS(active=name != "web_search_anysearch")),
        register_web_api=lambda route, handler, methods, desc: routes.update({route.rsplit("/", 1)[-1]: handler}),
    )
    memory = GroupMemoryStore(folder / "memory.sqlite3")
    plugin = NS(
        data_dir=folder,
        cfg=cfg,
        context=context,
        metrics=Observatory(),
        memory=memory,
        lore_db=StrinovaLoreDB(ROOT / "data" / "strinova_lore.sqlite3"),
        journal=Journal(context, folder, cfg, memory),
        social=NS(
            rooms={SIDE: NS(quiet_until=time.monotonic() + 1260)},
            window_seconds=WINDOW,
            window_turns=TURNS,
            planner=NS(mode="llm", ready=True, provider=LITE_ID),
        ),
        mode_overrides={},
        search_resting={"web_search_tavily": (time.monotonic() + 1740, "quota")},
        search_stats=defaultdict(Counter),
        picture_stats=defaultdict(Counter),
        reply_usage=defaultdict(Counter),
        _digest_failures={},
    )
    evening = Evening(plugin)
    asyncio.run(evening.play())
    plugin.metrics.start -= 13 * 3600  # Counted since this morning.
    # The same registrations as main.py.
    if plugin.journal.enabled:
        context.register_web_api(f"/{PLUGIN}/review", plugin.journal.api, ["POST"], "")
    Panel(plugin).register(context)
    return routes


# ───────── serving ─────────


def find_bridge(given: str | None) -> Path:
    if given:
        return Path(given)
    spec = importlib.util.find_spec("astrbot")
    for base in spec.submodule_search_locations if spec and spec.submodule_search_locations else ():
        path = Path(base) / "dashboard" / "plugin_page_bridge.js"
        if path.is_file():
            return path
    raise SystemExit("Pass --bridge <AstrBot>/astrbot/dashboard/plugin_page_bridge.js: astrbot is not installed here.")


def serve(port: int, bridge: Path, routes: dict, request: Request) -> ThreadingHTTPServer:
    view = ROOT / "views" / "starboard" / "index.html"
    prefix = f"/api/v1/plugins/extensions/{PLUGIN}/"

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, kind, body, headers=None):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {"Cache-Control": "no-store"}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/":
                page = SHELL.replace("__PLUGIN__", json.dumps(PLUGIN))
                self.send(200, "text/html; charset=utf-8", page.encode("utf8"))
            elif url.path == "/view":
                query = parse_qs(url.query)
                theme = "dark" if query.get("theme") == ["dark"] else "light"
                inline = bridge.read_text(encoding="utf8") if "inline" in query else ""
                page = host_page(view.read_text(encoding="utf8"), theme, inline)
                self.send(200, "text/html; charset=utf-8", page.encode("utf8"), PAGE_HEADERS)
            elif url.path == BRIDGE_URL:
                self.send(200, "application/javascript; charset=utf-8", bridge.read_bytes(), PAGE_HEADERS)
            else:
                self.send(404, "text/plain; charset=utf-8", b"not found")

        def do_HEAD(self):
            self.send(200 if urlsplit(self.path).path in ("/", "/view", BRIDGE_URL) else 404, "text/plain", b"")

        def do_POST(self):
            name = self.path.removeprefix(prefix)
            handler = routes.get(name) if self.path.startswith(prefix) else None
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            if handler is None:
                body = {"status": "error", "message": "未找到该插件接口"}
                self.send(404, "application/json", json.dumps(body).encode("utf8"))
                return
            time.sleep(min(10, int(self.headers.get("X-Preview-Delay") or 0) / 1000))
            request.username, request.raw = self.headers.get("X-Preview-User") or "alice", raw
            data, status = asyncio.run(handler())
            self.send(status, "application/json", json.dumps(data, ensure_ascii=False).encode("utf8"))

        def log_message(self, form, *args):
            if len(args) > 1 and str(args[1]) != "200":  # Quiet unless something went wrong.
                sys.stderr.write(f"{args[1]} {self.path}\n")

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=6188)
    parser.add_argument("--bridge", help="AstrBot's astrbot/dashboard/plugin_page_bridge.js")
    parser.add_argument("--no-review", action="store_true", help="start with review switched off")
    args = parser.parse_args()
    script = find_bridge(args.bridge)
    current = stand_in_host()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        server = serve(args.port, script, stage(Path(temp), not args.no_review), current)
        print(f"星空板预览：http://127.0.0.1:{args.port}/  （Ctrl+C 结束）", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
