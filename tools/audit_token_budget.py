#!/usr/bin/env python3
"""Compare how much input two versions of the plugin send for the same invented group chat.

Both versions run for real inside a small offline model of the AstrBot host, which assembles,
saves and repeats messages like 4.29.4 and 4.30.5. Nothing is sent anywhere and no model is
called: the lookups of each turn are scripted. Token counts are estimates.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
import importlib
import inspect
import io
import json
import logging
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from types import SimpleNamespace as NS

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = (
    "__init__.py", "main.py", "persona.json", "_conf_schema.json", "metadata.yaml",
    "xiaohui", "data/strinova_lore.sqlite3",
)
V052 = "6221b19"

# Implicit caching of Gemini 4, read in December 2026: only a prefix of at least 4,096 tokens
# counts, the last 2,050 tokens never do, and cached input costs 5% of the normal price.
MIN_PREFIX, TAIL, CACHED_PRICE = 4096, 2050, 0.05

ROOM = (
    "今晚有人开黑吗，我八点到家", "先吃饭先吃饭", "刚换的键盘手感好怪，回车键比原来的硬好多",
    "你那是轴体没压到底吧", "笑死，昨天那把谁把自己炸飞了", "别提了，我在掩体后面站着都能被蹭到",
    "[Image: 一张外卖照片，塑料碗里是番茄牛腩面，旁边有一罐冰可乐和一次性筷子，桌上放着键盘和耳机，"
    "画面右下角能看到显示器的一角，屏幕上是游戏的结算界面，比分为十一比九，光线偏黄]",
    "看饿了", "这家面不错，就是配送要四十分钟", "周末的聚会地点定了没", "还在投票，目前桌游店领先两票",
    "我想去唱歌", "你上次唱到一半嗓子就哑了", "那是感冒！", "显卡驱动更新之后帧数掉了一截，有人一样吗",
    "回退到上一版就好了，我也是昨天弄的", "好家伙，我折腾了一晚上还以为是散热",
    "今天降温了，出门记得加衣服", "下雨天最适合睡觉", "明天早八，救命", "你早八还在这聊天",
    "快了快了，再看一集就睡",
)
PEOPLE = ("阿澈", "半夏", "老陶", "椰子", "小满", "北川", "团子", "麦子")


@dataclass(frozen=True)
class Case:
    name: str
    text: str
    lookups: tuple[str, ...] = ()
    followup: bool = False


def skill(one: str) -> Case:
    return Case("卡丘技能单轮", f"{one}主动技能觉醒三怎么点")


def chain(one: str, two: str) -> Case:
    queries = [f"{who} {what}" for what in ("主动技能 数值", "大招 数值", "觉醒 效果") for who in (one, two)]
    return Case(
        "卡丘多跳检索", f"帮我对比一下{one}和{two}的主动技能和大招", (*queries, f"{one} {two} 弦能增幅网络")
    )


BANTER = Case("闲聊", "哈哈哈笑死，小绘快来看他们")
FOLLOWUP = Case("免 @ 续聊", "那你呢，今晚也熬夜吗", followup=True)
STORY = Case("卡丘剧情单轮", "米雪儿是不是在你家住过院")
ADVICE = Case("严肃顾问", "请问 nginx 反代 websocket 一直报 502 怎么排查")
PAIRS = (("星绘", "心夏"), ("香奈美", "米雪儿"), ("奥黛丽", "令"), ("梅瑞狄斯", "玛德蕾娜"))
CASES = (BANTER, FOLLOWUP, skill("星绘"), STORY, chain(*PAIRS[0]), ADVICE)


def session(rounds: int) -> list[Case]:
    """Five mixed turns per round. Every round asks about other characters."""
    talk = [(BANTER, skill(one), chain(one, two), FOLLOWUP, ADVICE) for one, two in PAIRS[:rounds]]
    return [case for five in talk for case in five]


@lru_cache(maxsize=None)
def tokens(text: str) -> float:
    """The same rule of thumb as AstrBot's EstimateTokenCounter."""
    other = len(re.sub("[一-鿿]+", "", text))
    return (len(text) - other) * 0.6 + other * 0.3


class Event:
    """The part of AstrMessageEvent that the plugin touches while a request is prepared."""

    unified_msg_origin = "audit:GroupMessage:room"

    def __init__(self, comp, case: Case, sender: str) -> None:
        self.chain = [comp.Plain(text=case.text)]
        self.message_str = case.text
        self.message_obj = NS(message_id="m")
        self.is_at_or_wake_command = not case.followup
        self.sender = sender
        self.extra = {"_xh_previous": NS(remaining=1)} if case.followup else {}

    def get_group_id(self):
        return "room"

    def get_sender_id(self):
        return self.sender

    get_sender_name = get_sender_id

    def get_self_id(self):
        return "bot"

    def get_messages(self):
        return self.chain

    def is_stopped(self):
        return False

    def get_extra(self, key, default=None):
        return self.extra.get(key, default)

    def set_extra(self, key, value):
        self.extra[key] = value


def stub_host() -> None:
    """Provide the AstrBot names that the plugin imports. None of them can reach a network."""

    def module(name, **members):
        sys.modules[name] = mod = ModuleType(name)
        mod.__path__ = []
        vars(mod).update(members)
        if "." in name:
            parent, attr = name.rsplit(".", 1)
            setattr(sys.modules[parent], attr, mod)

    class Filters:
        EventMessageType = NS(GROUP_MESSAGE=1, PRIVATE_MESSAGE=2)
        PermissionType = NS(ADMIN=1)

        def __getattr__(self, _):
            return lambda *a, **kw: lambda handler: handler

    class Star:
        def __init__(self, context):
            self.context = context

    logger = logging.getLogger("audit")
    logger.addHandler(logging.NullHandler())
    logger.propagate = False
    module("astrbot")
    module("astrbot.api", logger=logger, AstrBotConfig=dict)
    kinds = ("Plain", "At", "AtAll", "Face", "Json", "Nodes", "Image", "Reply")
    module("astrbot.api.message_components", **{k: type(k, (NS,), {}) for k in kinds})
    module("astrbot.api.provider", LLMResponse=NS, ProviderRequest=NS)
    module("astrbot.api.star", Star=Star, Context=object, StarTools=NS())
    module("astrbot.api.event", filter=Filters(), AstrMessageEvent=Event)
    module("astrbot.core")
    module("astrbot.core.star")


@dataclass
class Version:
    """One copy of the plugin with its own settings, library and invented group memory."""

    tree: Path
    label: str

    def load(self, data: Path):
        star = sys.modules["astrbot.api.star"]
        star.StarTools.get_data_dir = lambda _: data
        schema = json.loads((self.tree / "_conf_schema.json").read_text("utf8"))
        context = NS(get_config=lambda umo: {}, get_registered_star=lambda name: None)
        plugin = importlib.import_module(f"{self.tree.name}.main").XiaohuiCorePlugin
        return plugin(context, {k: v["default"] for k, v in schema.items()})

    def start(self):
        """Start the plugin on its own copy of the same invented group history."""
        memory = self.tree.with_name(f"{self.tree.name}_memory")
        if not memory.exists():
            memory.mkdir()
            self.fill(self.load(memory))
        data = Path(tempfile.mkdtemp(dir=self.tree.parent))
        shutil.copytree(memory, data, dirs_exist_ok=True)
        return self.load(data)

    @staticmethod
    def fill(app) -> None:
        umo = Event.unified_msg_origin
        for n in range(5):
            notes = [
                {"sender_id": p, "nickname": p, "kind": "trend", "note": f"最近在准备第{n + 1}场聚会的桌游"}
                for p in PEOPLE[n : n + 3]
            ]
            for i in range(40):
                person = PEOPLE[(n + i) % len(PEOPLE)]
                app.memory.record_message(umo, person, person, ROOM[(n + i) % len(ROOM)])
            last = app.memory.fetch_unsummarized_batch(umo, limit=99)[-1]["id"]
            digest = (
                f"第{n + 1}段：大家先聊晚饭和外卖，再约周末的桌游聚会。{PEOPLE[n]}抱怨显卡驱动更新后掉帧，"
                f"{PEOPLE[n + 1]}建议回退到上一版并分享了自己的经过。之后话题转到键盘手感和明天的早课，气氛轻松。"
            )
            app.memory.commit_digest(umo, int(last), 40, digest, notes)


@dataclass
class Request:
    """What one call to the model consists of, in the order that Gemini 4 caches it."""

    segments: list[str]
    total: float = 0
    cached: float = 0

    def shared(self, other: Request) -> float:
        size = 0.0
        for mine, theirs in zip(self.segments, other.segments):
            if mine == theirs:
                size += tokens(mine)
                continue
            same = next((i for i, (a, b) in enumerate(zip(mine, theirs)) if a != b), None)
            return size + tokens(mine[: min(len(mine), len(theirs)) if same is None else same])
        return size


@dataclass
class Chat:
    """The host's side of one conversation, including a perfect prefix cache."""

    app: object
    persona: str
    declare: Callable[[str], str]
    room: int
    cold: bool = False
    limit: tuple[int, int] = (-1, 1)
    history: list[dict] = field(default_factory=list)
    requests: list[Request] = field(default_factory=list)
    turns: int = 0

    def send(self, req, tools: str, messages: list[dict], start: int) -> None:
        texts = [json.dumps(m, ensure_ascii=False) for m in messages]
        request = Request([tools, req.system_prompt, *texts])
        request.total = sum(map(tokens, request.segments))
        warm = self.requests[start:] if self.cold else self.requests[-40:]
        prefix = min(max(map(request.shared, warm), default=0), request.total - TAIL)
        request.cached = prefix if prefix >= MIN_PREFIX else 0
        self.requests.append(request)

    async def turn(self, case: Case) -> NS:
        """Play one turn. The scripted model stops looking things up once it is told to."""
        most, drop = self.limit
        begins = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        if 0 < most <= len(begins):
            self.history = self.history[begins[drop - most] :]
        sender = PEOPLE[0] if case.followup else PEOPLE[self.turns % 3]
        event = Event(sys.modules["astrbot.api.message_components"], case, sender)
        offset = self.turns * 7
        lines = [
            f"[{PEOPLE[(offset + i) % 8]}/20:{i // 60:02d}:{i % 60:02d}]: {ROOM[(offset + i) % len(ROOM)]}"
            for i in range(self.room)
        ]
        dump = (
            "<system_reminder>You are in a group chat. Belows are group chat context after your last "
            "reply:\n--- BEGIN CONTEXT---\n" + "\n".join(lines) + "\n--- END CONTEXT ---\n</system_reminder>"
        )
        sign = f"<system_reminder>User ID: {sender}, Nickname: {sender}\nCurrent datetime: 20:{self.turns:02d}</system_reminder>"
        req = NS(
            prompt=case.text,
            system_prompt=self.persona,
            contexts=copy.deepcopy(self.history),
            # The builtin group chat block is temporary, the sender and the time are saved.
            extra_user_content_parts=[
                {"type": "text", "text": sign},
                {"type": "text", "text": dump, "_no_save": True},
            ],
            image_urls=[],
            func_tool=None,
            conversation=NS(cid="c"),
        )
        await self.app.on_llm_request(event, req)
        tools = self.declare(event.get_extra("_xiaohui_turn_mode", ""))
        prompt = {"type": "text", "text": case.text}
        user = {"role": "user", "content": [prompt, *req.extra_user_content_parts]}
        messages = [*req.contexts, user]
        start, returned = len(self.requests), 0
        self.send(req, tools, messages, start)
        for n, query in enumerate(case.lookups):
            result = await self.app.search_strinova_wiki(event, query)
            returned += len(result)
            call = {"name": "search_strinova_wiki", "arguments": json.dumps({"query": query}, ensure_ascii=False)}
            ident = f"call_{self.turns}_{n}"
            messages += [
                {"role": "assistant", "content": None, "tool_calls": [{"id": ident, "type": "function", "function": call}]},
                {"role": "tool", "tool_call_id": ident, "content": result},
            ]
            self.send(req, tools, messages, start)
            if "不要再次回想" in result:
                break
        saved = [prompt, *(p for p in req.extra_user_content_parts if not p.get("_no_save"))]
        messages[len(req.contexts)] = {"role": "user", "content": saved}
        answer = "嗯，先看主动技能，再看大招。" * (12 if case.lookups else 4)
        self.history = json.loads(json.dumps([*messages, {"role": "assistant", "content": answer}]))
        self.turns += 1
        temporary = sum(len(p["text"]) for p in req.extra_user_content_parts if p.get("_no_save"))
        return NS(
            system=req.system_prompt,
            temporary=temporary,
            injected=sum(map(len, await self.injected(req))),
            returned=returned,
            requests=self.requests[start:],
        )

    async def injected(self, req) -> list[str]:
        """Find the library passages that went into the request, wherever they were put."""
        text = req.system_prompt + "".join(p["text"] for p in req.extra_user_content_parts)
        with self.app.lore_db._connect() as conn:
            rows = conn.execute("SELECT content FROM lore_chunks").fetchall()
        return [row["content"] for row in rows if row["content"] in text]


def common_start(texts: list[str]) -> int:
    first, last = min(texts), max(texts)
    return next((i for i, (a, b) in enumerate(zip(first, last)) if a != b), min(len(first), len(last)))


def hit_rate(requests: list[Request]) -> str:
    return f"{sum(r.cached for r in requests) / sum(r.total for r in requests):.0%}"


def price(requests: list[Request]) -> float:
    return sum(r.total - r.cached * (1 - CACHED_PRICE) for r in requests)


def table(header: tuple[str, ...], rows: list[tuple]) -> None:
    print("| " + " | ".join(header) + " |")
    print("|---|" + "---:|" * (len(header) - 1))
    for row in rows:
        print("| " + " | ".join(f"{x:,.0f}" if isinstance(x, (int, float)) else x for x in row) + " |")
    print()


async def audit(versions: list[Version], tools_chars: int, room: int) -> None:
    host_tools = ("builtin_tool: description, parameters; " * (tools_chars // 40 + 1))[:tools_chars]

    def chat(version: Version, trim: bool = False, **kw) -> Chat:
        app = version.start()
        own = "\n".join(
            inspect.getdoc(tool) or "" for tool in (app.search_strinova_wiki, app.recall_group_memory)
        )
        persona = json.loads((version.tree / "persona.json").read_text("utf8"))["system_prompt"]
        return Chat(app, persona, lambda mode: own if trim and mode == "casual" else own + host_tools, room, **kw)

    print(f"## 单轮（每种场景各自从空会话开始，群里有 {room} 条新消息）\n")
    rows, systems = [], {v.label: [] for v in versions}
    for case in CASES:
        for version in versions:
            turn = await chat(version).turn(case)
            systems[version.label].append(turn.system)
            rows.append((case.name, version.label, turn))
    fixed = {label: common_start(texts) for label, texts in systems.items()}
    table(
        ("场景", "版本", "固定系统提示字数", "当轮变动块字数", "其中设定注入", "工具返回字数", "请求次数", "累计输入 token"),
        [
            (
                name, label, fixed[label], len(t.system) - fixed[label] + t.temporary, t.injected, t.returned,
                len(t.requests), sum(r.total for r in t.requests),
            )
            for name, label, t in rows
        ],
    )
    print("多跳场景按脚本查 7 次，收到“不要再次回想”就停。真实模型查几次由它自己决定。\n")

    print(f"## 连续对话（每 5 轮：{'、'.join(c.name for c in session(1))}）\n")
    talks = {
        "5 轮": session(1), "20 轮": session(4),
        "20 轮，模型不调用工具": [replace(case, lookups=()) for case in session(4)],
    }
    rows, costs = [], {name: [] for name in talks}
    for name, cases in talks.items():
        for version in versions:
            talk = chat(version)
            openings = [(await talk.turn(case)).requests[0] for case in cases]
            sent = talk.requests
            characters = sum(len(s) for r in sent for s in r.segments)
            history = sum(len(json.dumps(m, ensure_ascii=False)) for m in talk.history)
            costs[name].append(price(sent))
            rows.append((
                name, version.label, len(sent), characters, sum(r.total for r in sent),
                hit_rate(sent), hit_rate(openings[1:]), price(sent), history,
            ))
    table(
        (
            "长度", "版本", "请求次数", "累计输入字数", "累计输入 token", "可命中缓存", "每轮首个请求可命中",
            "折算 token", "会话历史字数",
        ),
        rows,
    )
    print(f"折算 token = 未缓存 + 缓存 × {CACHED_PRICE}，与输入费用成正比。缓存按理想情况估算。")
    if len(versions) == 2:
        shares = "；".join(f"{name}：{new / old:.0%}" for name, (old, new) in costs.items())
        print(f"输入费用与改前之比：{shares}。")

    print("\n## 工具声明：一直挂全部工具，还是闲聊时摘掉宿主工具\n")
    rows, gaps = [], []
    for cold, label in ((False, "轮与轮之间缓存有效"), (True, "每轮开始时缓存都已失效")):
        sums = []
        for trim in (False, True):
            talk = chat(versions[-1], trim, cold=cold)
            for case in session(4):
                await talk.turn(case)
            sums.append(price(talk.requests))
        gaps.append(sums[1] - sums[0])
        rows.append((label, *sums, f"{sums[1] / sums[0] - 1:+.0%}"))
    table(("20 轮混合对话的折算 token", "固定工具", "按模式裁剪", "裁剪后的变化"), rows)
    warm, cold = gaps
    if warm > 0 > cold:
        print(f"跨轮缓存存活率高于约 {cold / (cold - warm):.0%} 时固定更省，低于它时裁剪更省。")

    print("\n## 宿主的历史上限：超出后一次丢几轮\n")
    rows = []
    for most, drop in ((-1, 1), (40, 20), (40, 1)):
        talk = chat(versions[-1], limit=(most, drop))
        for case in session(4) * 6:
            await talk.turn(case)
        sent = talk.requests[len(talk.requests) // 3 :]
        name = f"最多 {most} 轮，一次丢 {drop} 轮" if most > 0 else "不限轮数"
        rows.append((name, sum(r.total for r in sent) / len(sent), hit_rate(sent), price(sent) / len(sent)))
    table(("120 轮混合对话的后 80 轮", "平均每次输入 token", "可命中缓存", "平均每次折算 token"), rows)


def collect(ref: str, work: Path) -> list[Version]:
    """Export the old version from git and copy the runtime files of the working tree."""
    versions = []
    archive = subprocess.run(
        ["git", "archive", "--format=zip", ref, *RUNTIME], cwd=ROOT, capture_output=True, check=False
    )
    if archive.returncode == 0:
        with zipfile.ZipFile(io.BytesIO(archive.stdout)) as z:
            z.extractall(work / "audit_before")
        versions.append(Version(work / "audit_before", f"改前 {ref}"))
    else:
        print(f"找不到提交 {ref}，只统计当前代码。\n")
    tree = work / "audit_after"
    for name in RUNTIME:
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, tree / name, ignore=shutil.ignore_patterns("__pycache__"))
        else:
            shutil.copyfile(ROOT / name, tree / name)
    return [*versions, Version(tree, "当前代码")]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", default=V052, help="Git commit to compare with, default v0.5.2")
    parser.add_argument("--tools-chars", type=int, default=12000, help="Size of the host's own tool list")
    parser.add_argument("--room", type=int, default=30, help="New group messages before every turn")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.dont_write_bytecode = True
    stub_host()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        sys.path.insert(0, temp)
        started = time.perf_counter()
        asyncio.run(audit(collect(args.baseline, work), args.tools_chars, args.room))
        print(f"离线运行 {time.perf_counter() - started:.1f} 秒，没有请求任何模型或网络服务。")


if __name__ == "__main__":
    main()
