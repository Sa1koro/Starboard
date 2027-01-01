"""How long each step of one reply took and what it cost, kept for the review record.

Only numbers and fixed words are kept. A provider's error text may quote keys, links or
chat, so it is reduced to one of the words below before it goes anywhere.
"""

from __future__ import annotations

import re
import time

KEY = "_xh_trace"
# The counter keys of observatory.STAGE, plus "send": a called reply on its way out.
STEPS = ("vision", "views", "planner", "search", "requests", "recheck", "posted", "send")
_CODE = r"(?:code|status|http)\D{0,12}"  # A bare number in the text proves nothing.
_BLAME = (
    (
        "额度用完",
        r"insufficient[_ ](?:quota|balance|credit)|exceeded your current quota"
        r"|quota (?:is |has been )?(?:exhausted|exceeded)|余额不足|欠费|额度(?:已)?(?:耗尽|用完|不足)",
    ),
    ("被限流", _CODE + r"429\b|rate[ _-]?limit|too many requests|请求过于频繁|限流"),
    (
        "鉴权失败",
        _CODE + r"401\b|unauthori[sz]ed|authentication|invalid[ _]api[ _]?key|鉴权失败|未授权",
    ),
    ("服务拒绝访问", _CODE + r"403\b|forbidden|permission[ _]?denied"),
    ("找不到模型", _CODE + r"404\b|(?:provider|model).{0,80}not (?:found|exist)"),
    ("超时", r"timed?[ _-]?out|超时"),
    ("连不上服务", r"connect(?:ion)?[ _]?(?:error|refused|reset)|getaddrinfo|unreachable"),
    ("服务出错", _CODE + r"5\d\d\b|overloaded|internal server error"),
)


def elapsed(began: float) -> int:
    """Milliseconds since a time.monotonic() reading."""
    return max(0, round((time.monotonic() - began) * 1000))


def reported_model(response) -> str:
    """The model returned by the provider, when AstrBot exposes it."""
    raw = getattr(response, "raw_completion", None)
    for key in ("model", "model_version"):
        name = raw.get(key) if isinstance(raw, dict) else getattr(raw, key, None)
        if isinstance(name, str) and name.strip():
            return name.strip()
    return ""


def cost(response) -> int:
    """All tokens of one model call, cached input included. 0 when the host reports none."""
    usage = getattr(response, "usage", None)
    parts = (getattr(usage, k, 0) for k in ("input_other", "input_cached", "output"))
    return sum(int(n) for n in parts if type(n) in (int, float) and n > 0)


_STATUS = re.compile(_CODE + r"([45]\d\d)\b", re.I)
_REJECTION = re.compile(
    r"""(?:^|\b403\b(?:\s*[-:])?|\b(?:permissiondeniederror|code|type|reason|message|error)["']?\s*[:=])"""
    r"""\s*["']?blocked_(input|output)\b""", re.I,
)


def blame(exc: BaseException) -> str:
    """Classify errors without treating a quoted user prompt as a rejection signal."""
    text = str(exc)[:2000]
    status = getattr(exc, "status_code", None)
    if not status and (match := _STATUS.search(text)):
        status = int(match[1])
    if status == 451:
        return "输出拦截"
    if status in (None, 403):
        body = getattr(exc, "body", None)
        detail = body.get("error", body) if isinstance(body, dict) else None
        if isinstance(detail, dict):
            for field in ("code", "type", "reason", "message"):
                marker = str(detail.get(field, "")).strip().lower()
                if marker in ("blocked_input", "blocked_output"):
                    return "输入拦截" if marker == "blocked_input" else "输出拦截"
        if match := _REJECTION.search(text):
            return "输入拦截" if match[1].lower() == "input" else "输出拦截"
    if status == 401:
        return "鉴权失败"
    if status and str(status).startswith("5"):
        return "服务出错"
    said = f"{type(exc).__name__} status {status or '-'} {text}"
    return next((word for word, sign in _BLAME if re.search(sign, said, re.I)), "")


def mark(event, step, ms, *, tokens=0, note="", fault="", add=False):
    """Keep one step on the event. `add` is for a step that happens in two goes."""
    trace = event.get_extra(KEY, None)
    if trace is None:
        trace = {}
        event.set_extra(KEY, trace)
    if add and step in trace:
        ms += trace[step]["ms"]
    trace[step] = {"ms": ms, "tokens": tokens, "note": note, "fault": fault}


def tidy(trace) -> dict:
    """What may be stored: known steps, sane numbers, short words, and no empty fields."""
    kept = {}
    for step in STEPS:
        found = trace.get(step) if isinstance(trace, dict) else None
        if not isinstance(found, dict):
            continue
        row = {}
        for key, top in (("ms", 86_400_000), ("tokens", 100_000_000)):
            if type(found.get(key)) is int:
                row[key] = min(top, max(0, found[key]))
        for key in ("note", "fault"):
            if isinstance(found.get(key), str) and found[key]:
                row[key] = found[key][:80]
        if not row.get("tokens"):
            row.pop("tokens", None)
        kept[step] = row
    return kept
