"""Bounded, in-process counters. Only counts and fixed labels leave the bot."""

from __future__ import annotations

import re
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from pathlib import Path

from .retrieval import SOURCES, source_label

PLUGIN = "astrbot_plugin_xiaohui_core"


def _version() -> str:
    """metadata.yaml is the only place the version is written."""
    try:
        text = (Path(__file__).resolve().parents[1] / "metadata.yaml").read_text("utf-8")
    except OSError:
        return "v?"
    found = re.search(r"^version:[ \t]+(\S+)", text, re.MULTILINE)
    return found[1] if found else "v?"


VERSION = _version()

# One word per stage, shared by /xh_status, the panel and docs/glossary.md.
STAGE = {
    "views": "想接话",
    "planner": "判断",
    "requests": "起草",
    "posted": "主动开口",
    "direct": "点名",
    "followups": "续聊",
    "greetings": "问候",
    "muted": "静默",
    "cancelled": "撤销",
    "skipped": "旁听",
    "repeat": "去重",
    "search": "联网预查",
    "vision": "识图",
    "digest_ok": "记忆更新",
    "digest_failed": "摘要未完成",
    "digest_held": "摘要隔离",
}
REASON = {
    "life": "生活分享",
    "care": "关心近况",
    "game": "约游戏",
    "share": "图文分享",
    "unanswered": "等人回答",
    "bridge": "话题交错",
    "fade": "话题积累",
    "busy": "热聊插话",
    "praise": "夸奖或接梗",
    "clarify": "继续追问",
    "quiet": "静默期",
    "mute": "要求安静",
    "pause": "合并原发言人的补充",
    "picture_pass": "复核发现图片视角、事实或接话时机不合适",
    "resolved": "复核发现已有回答或前提改变",
    "withdrawn": "原发言人已收回问题",
    "occupied": "本群正在起草另一句",
    "attached": "图片已并入同一位群友的分享",
    "superseded": "后续消息已到",
    "duplicate": "重复追问",
    "cooldown": "发言冷却",
    "budget": "主动次数上限",
    "planner_limit": "判断次数上限",
    "planner_busy": "本群上一条消息仍在判断",
    "no_provider": "未配置搭话模型",
    "no_chat": "会话模型不可用",
    "wake_prefix": "会话设有唤醒前缀",
    "followup_pass": "判断模型认为没有接续上句",
    "not_allowed": "会话或权限变化",
    "stale": "上下文已变化",
    "planner_unavailable": "判断服务未配置",
    "planner_error": "判断失败",
    "pass": "保持旁听",
    "echo": "内容过于相似",
    "skip": "没有合适的接法",
    "error": "请求未完成",
    "timeout": "超时",
    "invalid": "格式无效",
    "no_tool": "无可用搜索工具",
    "hit": "获取到摘录",
    "miss": "没有可用证据",
    "no_caption": "图注缺失",
    "no_context": "缺少会话上下文",
    "low_value": "未通过主动搭话过滤",
    "reaction": "简短附和",
    "wrap": "话题收尾",
    "mention": "提到名字但未触发对话",
    "technical": "技术话题不主动插话",
    "attention": "未进入主动搭话候选",
    "other": "在回复别人",
    "soft": "轻量判断",
    "decision": "判断提供商",
    "llm": "轻量模型",
    "answered": "已有回应",
    "empty": "没有结果",
    "unavailable": "服务不可用",
    "denied": "权限不足",
    "unrelated": "结果与问题不符",
    "irrelevant": "结果与问题不符",
    "no_results": "没有结果",
    "forbidden": "服务拒绝访问",
    "blocked": "访问受限",
    "inactive": "工具未启用",
    "missing": "未注册工具",
    "no_subject": "缺少搜索对象",
    "tool_error": "工具报错",
    "parse": "返回格式不符",
    "sticker": "纯表情",
    "misconfigured": "搭话与主模型不一致",
    "malformed": "无法解析结果",
    "quota": "搜索免费额度耗尽",
    "rate_limit": "搜索临时限流",
    "unauthorized": "鉴权失败",
    "unsafe": "未发起外部查询",
    "stopped": "会话已中止",
    "runtime": "执行接口不可用",
}


@dataclass
class Metrics:
    counts: Counter = field(default_factory=Counter)
    reasons: Counter = field(default_factory=Counter)
    modes: Counter = field(default_factory=Counter)
    events: deque = field(default_factory=lambda: deque(maxlen=48))
    hours: dict = field(default_factory=dict)
    costs: Counter = field(default_factory=Counter)
    faults: Counter = field(default_factory=Counter)


class Observatory:
    def __init__(self):
        self.start = time.monotonic()
        self.groups: OrderedDict[str, Metrics] = OrderedDict()

    def group(self, umo: str) -> Metrics:
        if umo not in self.groups:
            if len(self.groups) >= 128:
                self.groups.popitem(last=False)
            self.groups[umo] = Metrics()
        return self.groups[umo]

    def record(self, umo: str, stage: str, reason: str = "") -> None:
        group = self.group(umo)
        group.counts[stage] += 1
        now = int(time.time())
        if stage in ("observed", "posted"):
            hour = now // 3600 * 3600
            group.hours.setdefault(hour, Counter())[stage] += 1
            while len(group.hours) > 24:
                del group.hours[min(group.hours)]
        if stage in STAGE:
            label = REASON.get(reason, STAGE[stage])
            if stage in ("digest_failed", "digest_held") and reason in {
                "超时", "服务拒绝访问", "鉴权失败", "被限流", "额度用完", "空回复", "格式错误",
                "缺少摘要", "读写失败", "输入拦截", "输出拦截", "群记忆排除词", "批次已变化",
                "找不到模型", "连不上服务", "服务出错", "请求未完成",
            }:
                label = reason
            if stage in ("skipped", "cancelled", "repeat", "muted"):
                group.reasons[label] += 1
            group.events.appendleft({"at": now, "stage": STAGE[stage], "reason": label})

    def usage(self, umo, task, tokens, fault=""):
        group = self.group(umo)
        if tokens:
            group.costs[task] += tokens
        if fault in ("输入拦截", "输出拦截", "恢复成功", "重试失败", "服务拒绝访问", "被限流", "额度用完"):
            group.faults[task + " · " + fault] += 1

    def mode(self, umo, mode):
        if mode in ("casual", "lore", "assistant"):
            self.group(umo).modes[mode] += 1

    def snapshot(self, plugin) -> dict:
        now = int(time.time())
        rows = []
        for i, (umo, group) in enumerate(self.groups.items(), 1):
            search = plugin.search_stats.get(umo, {})
            counts = {k: group.counts[k] for k in (*STAGE, "observed")}
            outcomes = Counter(
                {k: search.get(k, 0) for k in ("attempts", "hits", "miss")}
            )
            for key, value in search.items():
                if key in {
                    "missing",
                    "inactive",
                    "stopped",
                    "runtime",
                    "malformed",
                    "quota",
                    "rate_limit",
                    "unauthorized",
                    "forbidden",
                    "timeout",
                    "denied",
                    "error",
                    "empty",
                    "irrelevant",
                    "unsafe",
                }:
                    outcomes[REASON[key]] += value
            rows.append(
                {
                    "label": f"群 {i}",
                    "counts": counts,
                    "reasons": dict(group.reasons),
                    "modes": dict(group.modes),
                    "search": dict(outcomes),
                    "images": {
                        k: plugin.picture_stats.get(umo, {}).get(k, 0)
                        for k in ("seen", "caption", "follow", "targeted", "failed", "reused",
                                  "resized", "deferred", "tokens", "reported")
                    },
                    "costs": dict(group.costs),
                    "faults": dict(group.faults),
                    "tokens": {
                        k: plugin.reply_usage.get(umo, {}).get(k, 0)
                        for k in ("input_other", "input_cached", "output")
                    },
                    "events": list(group.events),
                    "hours": [
                        {
                            "at": h,
                            "observed": group.hours.get(h, {}).get("observed", 0),
                            "posted": group.hours.get(h, {}).get("posted", 0),
                        }
                        for h in range(now // 3600 * 3600 - 23 * 3600, now + 1, 3600)
                    ],
                }
            )
        planner = plugin.social.planner
        sources = search_available(
            plugin.context, plugin.cfg.get("search_sources", list(SOURCES))
        )
        return {
            "version": VERSION,
            "now": now,
            "uptime_s": int(time.monotonic() - self.start),
            "settings": {
                "planner_mode": planner.mode,
                "planner_ready": planner.ready,
                "smart_participation": bool(plugin.cfg.get("smart_participation")),
                "caption_only": bool(plugin.cfg.get("caption_only")),
                "search_enabled": bool(plugin.cfg.get("enable_anysearch")),
                "search_available": bool(sources),
                "search_sources": [source_label(name) for name in sources],
            },
            "groups": rows,
        }


def search_available(context, order, umo=None) -> list[str]:
    """Registered sources in order. Each request still checks its own permissions."""
    native = ""
    try:
        # The host attaches its selected search service per request, not to the registry.
        cfg = context.get_config(umo=umo).get("provider_settings", {})
        if cfg.get("web_search"):
            provider = cfg.get("websearch_provider", "tavily")
            native = f"web_search_{provider}".removesuffix("_ai_search")
    except (AttributeError, LookupError):
        pass
    found = []
    for name in dict.fromkeys(order):
        try:
            tool = context.get_llm_tool_manager().get_func(name)
        except (AttributeError, LookupError):
            tool = None
        if name == native or tool and tool.active:
            found.append(name)
    return found
