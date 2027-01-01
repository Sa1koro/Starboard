"""Collect observable decisions only, never provider internals or model reasoning."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import sqlite3
import time

from .observatory import REASON, VERSION
from .retrieval import source_label
from .review import ReviewStore
from .status import RESTING
from .trace import KEY as _TRACE
from .trace import cost, elapsed, mark, reported_model

log = logging.getLogger(__name__)
_KEY = "_starboard_review_row"
_ASKED, _READY = "_xh_asked", "_xh_ready"  # when the model was asked, when the text was ready


def _fingerprint(*parts):
    payload = "\n".join(str(s or "") for s in parts)
    return VERSION + " · " + hashlib.sha256(payload.encode("utf8")).hexdigest()[:12]


def _lookup_note(event, source):
    """Which sources refused before one answered, e.g. "Tavily 被限流，换到必应"."""
    tried = event.get_extra("_xh_search_tried", ()) or ()
    failed = "；".join(
        source_label(name) + " " + (RESTING.get(why) or REASON.get(why, "没有结果"))
        for name, why in tried
    )
    return failed + ("，换到" + source_label(source) if failed and source else "")


class Journal:
    """The same event follows observation, drafting, response and delivery."""

    def __init__(self, context, folder, cfg, memory):
        self.context = context
        self.cfg = cfg
        self.store = None
        self.last_failure = None
        if cfg.get("enable_review") is True:
            try:
                self.store = ReviewStore(
                    folder,
                    cfg,
                    memory if cfg.get("enable_group_memory", True) else None,
                )
            except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
                self._warn(exc)

    def _warn(self, exc):
        now = time.monotonic()
        if self.last_failure is None or now - self.last_failure > 60:
            log.warning("星空板审阅写入失败 (%s)，回复照常进行", type(exc).__name__)
            self.last_failure = now

    @property
    def enabled(self):
        return bool(self.store and self.store.enabled)

    async def api(self):
        from astrbot.api.web import json_response, request

        data = {"ok": False, "error": "请使用获准的后台账号"}
        if self.enabled and self.store.permitted(request.username):
            if len(await request.body()) > 32768:
                data = {"ok": False, "error": "请求过长"}
            else:
                data = await asyncio.to_thread(
                    self.store.handle, request.username, await request.json()
                )
        return json_response(data, headers={"Cache-Control": "no-store"})

    async def observe(self, event, text, quote, caption, has_image):
        if not self.enabled:
            return
        try:
            gid = str(event.get_group_id() or "")
            umo = event.unified_msg_origin
            if not self.store.allows(umo, gid) or event.get_extra(_KEY, None):
                return
            config = self.context.get_config(umo=umo)
            when = time.time() - max(
                0, time.monotonic() - event.get_extra("_xh_received", time.monotonic())
            )
            d = event.get_extra("_xh_decision", None)
            action = getattr(d, "action", "")
            waiting = bool(getattr(d, "delay", 0))
            previous = event.get_extra("_xh_previous", None)
            follow = previous is not None
            direct = action in ("direct", "hush_reply") or getattr(
                event, "is_at_or_wake_command", False
            )
            kind = "followup" if follow else "direct" if direct else "silent"
            why = getattr(d, "reason", "") or action
            label = getattr(getattr(event, "message_obj", None), "group_name", "") or (
                "群 · 尾号 " + gid[-3:]
            )
            details = {
                "动作": action or "未判定",
                "观察频率": self.cfg.get("observation_rate", 70),
                "参与意愿": self.cfg.get("initiative", 60),
                "判断方式": self.cfg.get("planner_mode", "local"),
            }
            if follow:
                details["接话关系"] = "新群友加入" if event.get_extra("_xh_join", False) else "原话题参与者"
                details["间隔消息"] = event.get_extra("_xh_gap", 0)
                details["续聊依据"] = "模型复核" if event.get_extra("_xh_review", False) else "本地关联"
            if waiting:
                details.update(
                    {
                        "候选得分": round(d.score, 3),
                        "等待秒数": d.delay,
                        "热聊": d.busy,
                        "开口阈值": round(
                            0.88
                            - 0.65 * float(details["参与意愿"]) / 100
                            + (0.18 if d.busy else 0),
                            3,
                        ),
                    }
                )
            reason = REASON.get(
                why,
                {
                    "direct": "点名",
                    "summon": "问候",
                    "followup": "续聊",
                    "hush_reply": "要求安静",
                    "nod": "简短回应",
                    "listen": "旁听",
                }.get(
                    action, "未取得图注" if has_image and not caption else "未进入候选"
                ),
            )
            state = {
                "at": when,
                "gid": gid,
                "umo": umo,
                "label": label,
                "nickname": event.get_sender_name(),
                "text": text or "[非文字消息]",
                "caption": caption,
                "quote": quote,
                "kind": kind,
                "reason": reason,
                "stage": "等待"
                if waiting
                else "旁听"
                if kind == "silent"
                else "待回复",
                "decision": details,
                "prompt_version": VERSION,
            }
            if previous and previous.review_id:
                state["previous_id"] = previous.review_id
            if has_image:
                received = event.get_extra("_xh_received", None)
                if received is not None:  # From the message to its caption.
                    mark(event, "vision", elapsed(received))
                state["vision_model"] = (
                    config.get("provider_ltm_settings", {}).get(
                        "image_caption_provider_id"
                    )
                    or ""
                )
            event.set_extra(_KEY, state)
            await self.write(event)
        except (TypeError, ValueError, AttributeError, KeyError, RuntimeError) as exc:
            self._warn(exc)

    @staticmethod
    def record_id(event):
        return (event.get_extra(_KEY, None) or {}).get("id")

    async def write(self, event, **updates):
        if not self.enabled:
            return
        row = event.get_extra(_KEY, None)
        if not row or row.get("reply"):
            return
        row.update(updates, trace=event.get_extra(_TRACE, None) or {})
        await asyncio.to_thread(self._persist, row)

    def _persist(self, row):
        try:
            self.store.capture(row["umo"], row["gid"], row["label"], row)
        except (sqlite3.Error, OSError, TypeError, ValueError, KeyError) as exc:
            self._warn(exc)

    async def optional(self, event, text):
        if not self.enabled:
            return
        row = event.get_extra(_KEY, None)
        if not row or row.get("kind") != "silent":
            return
        get = event.get_extra
        system = get("_xh_review_system", "")
        gate = get("_xh_gate", None)
        decision = get("_xh_decision", None)
        if not (system or gate or text or getattr(decision, "delay", 0)):
            return
        angle = get("_xh_review_angle", "")
        if gate:
            row["decision"]["起草期间新消息"] = gate.distance
            if get("_xh_quote_target", ""):
                row["decision"]["回复方式"] = "引用原消息"
        if angle:
            row["decision"]["接话方向"] = angle
        if get("_xh_picture_reason", ""):
            row["decision"]["话题理解"] = get("_xh_picture_reason")
        if get("_xh_review_prompt", ""):
            row["evidence"] = get("_xh_review_prompt")
            if get("_xh_picture_reason", ""):
                row["evidence"] += "\n【判断时的理解，供复盘】" + get("_xh_picture_reason")
        if system:
            row["prompt_version"] = _fingerprint(system)
            configured = self.cfg.get("chime_provider_id", "")
            model = getattr(gate, "model", "")
            row["model"] = model or configured
            row["mode"] = "casual"
            row["decision"]["模型依据"] = "供应商返回" if model else "搭话配置"
            if model and model != configured:
                row["decision"]["配置模型"] = configured
        cancelled = bool(gate and gate.is_set() and not text)
        draft = get("_xh_review_draft", "") or text
        reason = get("_xh_review_skip", "")
        if cancelled:
            reason = getattr(gate, "reason", "") or "superseded"
        if system and not text:
            if not draft:
                row["decision"]["起草状态"] = "未收到正文"
            elif getattr(gate, "complete", True):
                row["decision"]["起草状态"] = "完整草稿"
            else:
                row["decision"]["起草状态"] = "部分草稿"
        elif cancelled:
            row["decision"]["起草状态"] = "未开始起草"
        if reason:
            row["decision"]["未发原因"] = REASON.get(reason, reason)
        if text:
            event.set_extra(_READY, time.monotonic())
        await self.write(
            event,
            stage="已起草" if text else "已撤销" if cancelled else "未发出",
            reason=REASON.get(reason, row["reason"]),
            draft=draft,
        )

    async def request(self, event, req, mode, caption, directive, search):
        if not self.enabled:
            return
        row = event.get_extra(_KEY, None)
        if not row:
            return
        provider = event.get_extra("_xh_provider", None)
        if not provider:
            try:
                provider = await self.context.get_current_chat_provider_id(
                    umo=event.unified_msg_origin
                )
            except Exception:  # noqa: BLE001 - host versions raise different provider lookup errors
                provider = ""
        info = row["decision"]
        if background := event.get_extra("_xh_background", ""):
            info["本轮群记忆"] = background
        trimmed = event.get_extra("_xh_trimmed", {})
        if any(trimmed.values()):
            info["精简上下文"] = " · ".join(
                f"{label} {trimmed[key]}" for key, label in (
                    ("reasoning", "历史推理"), ("tools", "工具"), ("skills", "技能说明")
                ) if trimmed.get(key)
            )
        batch = event.get_extra("_xh_question_batch", None)
        if batch and batch.accepted.is_set():
            info["同题提问"] = len(batch.questions)
        info["模型依据"] = "会话配置，可能回退"
        info["预注入片段数"] = len(event.get_extra("_xh_lore_seen", ()) or ())
        result = event.get_extra("_xh_search_reason", "")
        source = event.get_extra("_xh_search_source", "")
        if caption:
            row["caption"] = caption
        trace = event.get_extra(_TRACE, None) or {}
        if "search" in trace:
            trace["search"]["note"] = _lookup_note(event, source)
        evidence = event.get_extra("_xh_evidence", "")
        if evidence:
            info["取证路径"] = evidence
        # Do not keep a copy of the system prompt, full history or retrieved pages.
        await self.write(
            event,
            kind="followup" if event.get_extra("_xh_previous", None) else "direct",
            stage="已请求",
            mode=mode or "",
            model=provider or getattr(req, "model", None) or "",
            prompt_version=_fingerprint(
                req.system_prompt,
                mode,
                directive.split("<xinghui_inner_memory>")[0].split(
                    "<strinova_reference>"
                )[0],
                search,
            ),
            search=" · ".join(
                str(s)
                for s in [source and source_label(source), REASON.get(result, result)]
                if s
            ),
            evidence=search or "",
        )
        event.set_extra(_ASKED, time.monotonic())

    async def recovery(self, event, result):
        row = event.get_extra(_KEY, None)
        if not self.enabled or not row:
            return
        row["decision"]["请求结果"] = result
        if result != "恢复成功":
            await self.write(event, stage="请求未完成", reason=result)

    async def response(self, event, resp):
        if not self.enabled or getattr(resp, "is_chunk", False):
            return
        row = event.get_extra(_KEY, None)
        if not row:
            return
        model = reported_model(resp)
        if event.get_extra("_xh_browser_busy", False):
            row["decision"]["浏览器"] = "会话已满，暂停 60 秒"
        if model:
            if row.get("model") and row["model"] != model:
                row["decision"]["配置模型"] = row["model"]
            row["model"] = model
            row["decision"]["模型依据"] = "供应商返回"
        usage = getattr(resp, "usage", None)
        if usage:
            for name, key in [
                ("输入未缓存", "input_other"),
                ("输入缓存", "input_cached"),
                ("输出", "output"),
            ]:
                row["decision"][name] = getattr(usage, key, 0) or 0
        row["decision"]["设定工具请求"] = event.get_extra("_xh_lore_searches", 0)
        asked = event.get_extra(_ASKED, None)
        if asked is not None:  # The whole turn, lookups by the model included.
            mark(event, "requests", elapsed(asked), tokens=cost(resp))
        event.set_extra(_READY, time.monotonic())
        await self.write(
            event, stage="已生成", draft=getattr(resp, "completion_text", "") or ""
        )

    def sent(self, event, kind, text, streaming=False) -> int | None:
        """Return the review id of the delivered message for a subsequent reply."""
        if not self.enabled:
            return
        row = event.get_extra(_KEY, None)
        if not row or row.get("reply"):
            return
        ready = event.get_extra(_READY, None)
        layout = event.get_extra("_xh_qq_layout", "")
        if layout:
            row["decision"]["回复方式"] = layout
        if ready is not None:
            mark(event, "posted" if kind == "chime" else "send", elapsed(ready))
        row.update(
            kind=kind,
            reply=text,
            stage="流式完成" if streaming else "已发送",
            trace=event.get_extra(_TRACE, None) or {},
        )
        self._persist(row)
        return row.get("id")
