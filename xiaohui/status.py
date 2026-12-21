"""The `/xh_status` reading as plain text. QQ shows no Markdown, so lines are short and flat."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from .observatory import STAGE
from .router import MODE_LABELS

# About 15 full-width characters: what a phone chat bubble shows without wrapping.
WIDTH = 30
PLANNERS = {"local": "本地判断", "llm": "轻量模型", "decision": "判断提供商"}
RESTING = {"quota": "额度用完", "unauthorized": "鉴权失败", "rate_limit": "被限流"}
DETAIL_WORDS = frozenset({"详细", "详情", "全部", "detail", "full", "all"})


@dataclass
class Source:
    label: str
    resting: str = ""  # A key of RESTING while the source is paused.
    seconds: int = 0


@dataclass
class Reading:
    version: str
    uptime: int
    lore: int
    in_group: bool = True
    active: bool = False  # Participation runs in this group.
    configured: bool = False  # Participation is switched on for the plugin.
    quiet: int = 0
    planner: str = "local"
    planner_ready: bool = True
    window: tuple[int, int] = (0, 0)
    override: str = "auto"
    counts: Mapping[str, int] = field(default_factory=dict)
    modes: Mapping[str, int] = field(default_factory=dict)
    all_modes: Mapping[str, int] = field(default_factory=dict)
    search_on: bool = False
    sources: list[Source] = field(default_factory=list)
    search: Mapping[str, int] = field(default_factory=dict)
    pictures: Mapping[str, int] = field(default_factory=dict)
    memory: Mapping[str, int] | None = None  # None while group memory is off.
    usage: Mapping[str, int] = field(default_factory=dict)
    digest_failures: int = 0


def width(text: str) -> int:
    """Columns in a chat bubble. Every non-ASCII character counts as full width."""
    return sum(1 if c.isascii() else 2 for c in text)


def span(seconds: int) -> str:
    minutes = max(0, seconds) // 60
    if minutes < 60:
        return f"{minutes} 分钟"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} 小时 {minutes % 60} 分"
    return f"{hours // 24} 天 {hours % 24} 小时"


def _fit(line: str) -> list[str]:
    """Break a long line at its commas so the client never wraps mid-phrase."""
    if width(line) <= WIDTH or "，" not in line:
        return [line]
    first, *clauses = line.split("，")
    lines = [first]
    for clause in clauses:
        joined = f"{lines[-1]}，{clause}"
        if width(joined) > WIDTH:
            lines.append("  " + clause)
        else:
            lines[-1] = joined
    return lines


def _spaced(label: str) -> str:
    return label + " " if label[-1:].isascii() else label


def _modes(counts: Mapping[str, int]) -> list[str]:
    parts = [f"{label} {counts.get(code, 0):,}" for code, label in MODE_LABELS.items()]
    line = " / ".join(parts)
    return [line] if width(line) <= WIDTH else parts


def alerts(r: Reading) -> list[str]:
    """What an administrator should look at, in plain words."""
    notes = []
    if not r.lore:
        notes.append("卡丘设定库没读到，请重装插件包")
    if r.search_on and not r.sources:
        notes.append("联网预查已开，没有可用来源")
    awake = [s.label for s in r.sources if not s.resting]
    for source in r.sources:
        if source.resting:
            cause = RESTING.get(source.resting, "暂停中")
            fallback = f"已换{awake[0]}" if awake else "暂无替补"
            notes.append(f"{_spaced(source.label)}{cause}，{fallback}")
    if r.planner != "local" and not r.planner_ready:
        notes.append("判断模型没配好，暂时只旁听")
    if r.in_group and r.configured and not r.active:
        notes.append("察言观色已开，本群条件没配齐")
    if r.quiet > 0:
        notes.append(f"被要求安静，还剩 {max(1, r.quiet // 60)} 分钟")
    if r.digest_failures:
        notes.append(f"群聊摘要连续失败 {r.digest_failures} 次")
    return notes


def render(r: Reading, detail: bool = False) -> str:
    notes = alerts(r)

    def n(mapping: Mapping[str, int], key: str) -> str:
        return f"{mapping.get(key, 0):,}"

    def stage(*keys: str) -> str:
        return "，".join(f"{STAGE[key]} {n(r.counts, key)} 次" for key in keys)

    health = f"{len(notes)} 处波动" if notes else "弦序列稳定"
    running = f"运行 {span(r.uptime)}" if r.uptime >= 60 else "刚刚启动"
    out = [f"✦ 星绘弦序列 · {r.version}", f"{health}，{running}", "", "【本次观测】"]

    if not r.in_group:
        out.append("私聊没有群聊读数")
    elif not r.active:
        out += ["察言观色：关，只回点名", stage("direct")]
    else:
        heard = f"听到 {n(r.counts, 'observed')} 条，{stage('views')}"
        if detail:
            out += [
                "察言观色：开",
                heard,
                stage("requests", "posted"),
                stage("cancelled", "skipped"),
                stage("muted", "repeat"),
                stage("direct", "followups"),
                stage("greetings"),
                f"判断方式：{PLANNERS.get(r.planner, r.planner)}",
            ]
            if r.planner != "local":
                out.append(f"模型{stage('planner')}")
            out.append(f"续聊窗口 {r.window[0]} 秒，最多 {r.window[1]} 轮")
        else:
            out += [heard, stage("direct", "followups"), stage("posted")]

    locked = MODE_LABELS.get(r.override)
    out += ["", f"【模式】锁定「{locked}」" if locked else "【模式】自动"]
    if detail and r.in_group:
        out += ["本群", *_modes(r.modes), "全部会话", *_modes(r.all_modes)]
    else:
        out += _modes(r.modes if r.in_group else r.all_modes)

    if detail:
        out += ["", f"【联网预查】{'开' if r.search_on else '关'}"]
        for index, source in enumerate(r.sources if r.search_on else (), 1):
            line = f"{index}. {source.label}"
            if source.resting:
                cause = RESTING.get(source.resting, "暂停中")
                line += f"：{cause}，停 {max(1, source.seconds // 60)} 分钟"
            out.append(line)
        if r.search_on:
            out.append(f"命中 {n(r.search, 'hits')} 次，没查到 {n(r.search, 'miss')} 次")
        out += [
            "",
            "【图片】",
            f"收到 {n(r.pictures, 'seen')} 张，有图注 {n(r.pictures, 'caption')} 张",
            f"追图 {n(r.pictures, 'follow')} 次，补读 {n(r.pictures, 'targeted')} 次",
            f"补读失败 {n(r.pictures, 'failed')} 次",
        ]

    out += ["", "【记忆】", f"卡丘设定 {r.lore:,} 条"]
    if r.memory is not None:
        out.append(f"群友 {n(r.memory, 'profiles')} 人，黑话 {n(r.memory, 'glossary')} 条")
        digests = f"摘要 {n(r.memory, 'digests')} 段"
        out.append(f"{digests}，原话 {n(r.memory, 'messages')} 条" if detail else digests)
    elif r.in_group:
        out.append("群记忆：关")

    if detail:
        cached = r.usage.get("input_cached", 0)
        total = cached + r.usage.get("input_other", 0)
        rate = f"{cached / total:.0%}" if total else "暂无"
        out += [
            "",
            "【用量样本】",
            f"最终回复 {n(r.usage, 'responses')} 条",
            f"输入 {total:,}，缓存命中 {rate}",
            f"输出 {n(r.usage, 'output')}",
            "只算最终回复，不是账单",
        ]

    if notes:
        out += ["", "【需要留意】", *notes]
    if not detail:
        out += ["", "详细读数：/xh_status 详细"]
    return "\n".join(part for line in out for part in (_fit(line) if line else [""]))
