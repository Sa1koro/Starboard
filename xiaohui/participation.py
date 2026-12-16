"""Bridge the local social policy to AstrBot's normal event pipeline."""

from __future__ import annotations

import asyncio
import re
import time
from dataclasses import replace

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.core.star.session_llm_manager import SessionServiceManager
from astrbot.core.star.session_plugin_manager import SessionPluginManager

from .followup import ReplyWindow
from .router import sanitize_casual_reply
from .social import Room, accept_chime, chime_instruction, topic

PLUGIN = "astrbot_plugin_xiaohui_core"


class Participation:
    def __init__(self, context, cfg):
        self.context = context
        self.cfg = cfg
        self.rooms: dict[str, Room] = {}
        self.pending: dict[str, asyncio.Event] = {}
        self.cooldown = max(300, int(cfg.get("chime_cooldown_seconds", 720)))
        self.hourly = max(0, int(cfg.get("chime_hourly_limit", 2)))
        self.closed = False
        self.windows: dict[str, ReplyWindow] = {}
        self.window_seconds = min(180, max(0, int(cfg.get("followup_seconds", 90))))
        self.window_turns = min(3, max(0, int(cfg.get("followup_turns", 2))))

    def enabled(self, event):
        if self.closed or not self.cfg.get("smart_participation", False):
            return False
        umo = event.unified_msg_origin
        cfg = self.context.get_config(umo=umo)
        active = cfg.get("provider_ltm_settings", {}).get("active_reply", {})
        ids = active.get("whitelist") or []
        # Keep AstrBot's master switch and allowlist. Never race native random replies.
        return (
            bool(cfg.get("provider_settings", {}).get("enable"))
            and active.get("enable")
            and active.get("method") == "possibility_reply"
            and active.get("possibility_reply") == 0
            and (str(event.get_group_id()) in ids or umo in ids)
        )

    def cancel(self, umo):
        gate = self.pending.pop(umo, None)
        if gate:
            gate.set()

    def close(self):
        self.closed = True
        self.windows.clear()
        for key in list(self.pending):
            self.cancel(key)

    def begin(self, event, quote):
        umo = event.unified_msg_origin
        self.cancel(umo)
        if not self.enabled(event):
            self.windows.pop(umo, None)
            return
        sender = str(event.get_sender_id() or "")
        if not sender or sender == str(event.get_self_id()):
            return
        chain = event.get_messages()
        # Only the author's own words may summon or silence the bot, never quoted text or image OCR.
        text = " ".join(c.text for c in chain if isinstance(c, Comp.Plain)).strip()
        if text.startswith("/") or event.get_extra("handlers_parsed_params", {}):
            self.windows.pop(umo, None)
            return
        me = str(event.get_self_id())
        quoted = any(
            isinstance(c, Comp.Reply) and str(c.sender_id) == me for c in chain
        )
        at_me = any(isinstance(c, Comp.At) and str(c.qq) == me for c in chain)
        other = not at_me and (
            any(isinstance(c, (Comp.At, Comp.AtAll)) for c in chain)
            or any(isinstance(c, Comp.Reply) and str(c.sender_id) != me for c in chain)
        )
        media = any(
            not isinstance(c, (Comp.At, Comp.Plain, Comp.Reply, Comp.Face))
            for c in chain
        )
        if not at_me and any(
            isinstance(c, Comp.AtAll) or (isinstance(c, Comp.At) and str(c.qq) == "all")
            for c in chain
        ):
            self.windows.pop(umo, None)
            event.should_call_llm(True)
            return
        room = self.rooms.setdefault(umo, Room())
        now = time.monotonic()
        previous = self.windows.pop(umo, None)
        intent = "stop"
        if (
            previous
            and not event.is_at_or_wake_command
            and now >= room.quiet_until
            and self.window_seconds
            and self.window_turns
        ):
            intent = previous.classify(
                sender,
                text,
                now,
                self.window_seconds,
                directed_elsewhere=other,
                media=media,
            )
            if intent == "ignore":
                self.windows[umo] = previous
        continuing = intent in ("continue", "quiet")
        d = room.observe(
            text,
            sender,
            now,
            direct=event.is_at_or_wake_command or continuing,
            quoted_bot=quoted,
            other=other,
            attachment=media,
            quote=quote,
            cooldown=self.cooldown,
            hourly=self.hourly,
        )
        if intent == "quiet" and not event.is_at_or_wake_command:
            d = replace(d, action="mute", delay=0)
        if previous and intent == "continue" and d.action == "direct":
            d = replace(d, action="followup")
            event.set_extra("_xh_previous", previous)
        room.counters[d.action] += 1
        event.set_extra("_xh_decision", d)
        if d.action in ("repeat", "mute", "nod", "summon"):
            # In 4.29.4 True prevents the additional default request, including a quoted bot reply.
            event.should_call_llm(True)
        if d.delay:
            gate = asyncio.Event()
            self.pending[umo] = gate
            event.set_extra("_xh_gate", gate)

    async def allowed(self, event):
        umo = event.unified_msg_origin
        return (
            self.enabled(event)
            and not event.is_stopped()
            and not event.get_result()
            and not getattr(event, "_has_send_oper", False)
            and await SessionServiceManager.is_session_enabled(umo)
            and await SessionServiceManager.is_llm_enabled_for_session(umo)
            and await SessionPluginManager.is_plugin_enabled_for_session(umo, PLUGIN)
        )

    def delivered(self, event, text):
        """Only a delivered direct reply opens a window. A delayed chime never opens one."""
        umo = event.unified_msg_origin
        self.sent(umo, text)
        self.windows.pop(umo, None)
        d = event.get_extra("_xh_decision", None)
        if (
            not d
            or d.action not in ("direct", "followup", "summon")
            or not self.enabled(event)
        ):
            return
        if not self.window_seconds or not self.window_turns or not text.strip():
            return
        now = time.monotonic()
        if now < self.rooms[umo].quiet_until:
            return
        prior = event.get_extra("_xh_previous", None)
        left = (
            prior.remaining - 1
            if d.action == "followup" and prior
            else self.window_turns
        )
        if left <= 0:
            return
        cid = event.get_extra("_xh_dialog_cid", "")
        if not cid and d.action != "summon":
            return
        self.windows[umo] = ReplyWindow(
            str(event.get_sender_id()),
            cid,
            now,
            left,
            bool(re.search(r"[?？][。！…~～\s]*$", text)),
            topic(event.message_str or "") or topic(text),
        )

    async def request_followup(self, event):
        """Bind a single high-confidence follow-up to the existing conversation via AstrBot."""
        prev = event.get_extra("_xh_previous", None)
        if not prev or not await self.allowed(event):
            return None
        umo = event.unified_msg_origin
        if not event.message_str or str(event.get_sender_id()) != prev.sender:
            return None
        if (
            self.context.get_config(umo=umo)
            .get("provider_settings", {})
            .get("wake_prefix")
        ):
            return None
        provider = await self.context.get_current_chat_provider_id(umo=umo)
        if not provider or provider != self.cfg.get("chime_provider_id", ""):
            return None
        manager = self.context.conversation_manager
        cid = await manager.get_curr_conversation_id(umo)
        if not cid or prev.cid and cid != prev.cid:
            return None
        conversation = await manager.get_conversation(umo, cid)
        if not conversation or not await self.allowed(event):
            return None
        now = time.monotonic()
        if (
            self.closed
            or now < self.rooms[umo].quiet_until
            or now - prev.opened > self.window_seconds
            or self.rooms[umo].last_bot > prev.opened
        ):
            return None
        self.rooms[umo].counters["continued"] += 1
        return event.request_llm(
            prompt=event.message_str,
            conversation=conversation,
            session_id=event.session_id,
        )

    async def reply(self, event):
        decision = event.get_extra("_xh_decision", None)
        if not decision or self.closed:
            return ""
        umo = event.unified_msg_origin
        room = self.rooms[umo]
        if decision.action == "summon":
            if not await self.allowed(event):
                return ""
            return room.greeting(event.message_str or "")
        if not decision.delay:
            return ""
        gate = event.get_extra("_xh_gate", None)
        if not gate or gate.is_set():
            return ""
        try:
            # Only this candidate's handler waits. AstrBot schedules other messages independently.
            if event.get_result() or event.is_stopped():
                return ""
            try:
                await asyncio.wait_for(gate.wait(), timeout=decision.delay)
                return ""
            except asyncio.TimeoutError:
                pass
            if gate.is_set() or not await self.allowed(event):
                return ""
            pid = await self.context.get_current_chat_provider_id(umo=umo)
            if not pid or pid != self.cfg.get("chime_provider_id", ""):
                return ""
            now = time.monotonic()
            if gate.is_set() or not room.can_offer(now, self.cooldown, self.hourly):
                return ""
            prompt = room.prompt(decision, now)
            if not prompt:
                return ""
            # Charge the rate limit for attempts too, including SKIP, timeout and provider errors.
            room.attempts.append(now)
            if decision.threads:
                room.last_bridge = now
            room.counters["requests"] += 1
            result = await asyncio.wait_for(
                self.context.llm_generate(
                    chat_provider_id=pid,
                    system_prompt=chime_instruction(decision),
                    prompt=prompt,
                    contexts=[],
                    persist=False,
                ),
                timeout=28,
            )
            if not await self.allowed(event) or gate.is_set():
                return ""
            return accept_chime(
                sanitize_casual_reply(result.completion_text or ""), decision.allow_joke
            )
        except Exception as exc:  # noqa: BLE001 - optional generation errors must stay out of the group
            logger.warning(
                f"[XiaohuiCore] Skipping optional reply: {type(exc).__name__}"
            )
            return ""
        finally:
            if self.pending.get(umo) is gate:
                self.pending.pop(umo, None)

    def sent(self, umo, text):
        if umo in self.rooms:
            self.cancel(umo)
            self.rooms[umo].said(time.monotonic(), text)
