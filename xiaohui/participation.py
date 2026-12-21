"""AstrBot adapter: priority lanes, delayed observation, dispatch and cancellation."""

from __future__ import annotations

import asyncio
import random
import re
import time
from dataclasses import replace

import astrbot.api.message_components as Comp
from astrbot.api import logger

from .attention import contains, is_echo, question, semantic_text
from .capabilities import shared_content
from .compat import session_allows
from .followup import ReplyWindow, is_praise
from .observatory import PLUGIN, Observatory
from .planner import ANGLES, Planner, bounded_rate, conversation_hint
from .router import sanitize_casual_reply
from .social import (
    LAUGH,
    Decision,
    Room,
    accept_chime,
    chime_instruction,
    compact,
    topic,
)
from .trace import blame, cost, elapsed, mark


def _judged(event, verdict, note=""):
    """Keep the planner's time and tokens for the review record, if it was asked at all."""
    if verdict.ms is not None:
        mark(
            event,
            "planner",
            verdict.ms,
            tokens=verdict.tokens,
            note=note,
            fault=verdict.fault,
        )


class Participation:
    def __init__(self, context, cfg, metrics=None, glossary=None):
        self.context = context
        self.cfg = cfg
        self.metrics = metrics or Observatory()
        self.glossary = glossary
        self.planner = Planner(context, cfg, self.metrics)
        self.rooms: dict[str, Room] = {}
        self.pending: dict[str, asyncio.Event] = {}
        self.busy_draft: dict[str, tuple[asyncio.Event, str, float, int]] = {}
        self.windows: dict[str, ReplyWindow] = {}
        self.inflight: dict[str, tuple[str, str, float]] = {}
        self.cooldown = max(60, int(cfg.get("chime_cooldown_seconds", 720)))
        self.hourly = max(0, min(20, int(cfg.get("chime_hourly_limit", 2))))
        self.view_rate = bounded_rate(cfg.get("observation_rate", 70))
        self.initiative = bounded_rate(cfg.get("initiative", 60))
        self.window_seconds = min(180, max(0, int(cfg.get("followup_seconds", 90))))
        self.window_turns = min(3, max(0, int(cfg.get("followup_turns", 2))))
        self.closed = False

    def enabled(self, event):
        if self.closed or not self.cfg.get("smart_participation", False):
            return False
        umo = event.unified_msg_origin
        cfg = self.context.get_config(umo=umo)
        active = cfg.get("provider_ltm_settings", {}).get("active_reply", {})
        ids = active.get("whitelist") or []
        return bool(
            event.get_group_id()
            and cfg.get("provider_settings", {}).get("enable")
            and active.get("enable")
            and active.get("method") == "possibility_reply"
            and active.get("possibility_reply") == 0
            and (str(event.get_group_id()) in ids or umo in ids)
        )

    def cancel(self, umo, reason="superseded"):
        gate = self.pending.pop(umo, None)
        self.busy_draft.pop(umo, None)
        if gate and not gate.is_set():
            gate.set()
            self.metrics.record(umo, "cancelled", reason)

    def close(self):
        self.closed = True
        self.windows.clear()
        self.inflight.clear()
        for key in list(self.pending):
            self.cancel(key)

    def _store(self, event, d):
        umo = event.unified_msg_origin
        room = self.rooms[umo]
        room.counters[d.action] += 1
        event.set_extra("_xh_decision", d)
        if d.action in ("repeat", "mute", "nod", "summon") or (
            d.reason == "other" and event.is_at_or_wake_command
        ):
            # Prevent the default request, not other plugins.
            event.should_call_llm(True)
        if d.action in ("mute", "hush_reply"):
            self.metrics.record(umo, "muted", "mute")
        elif d.action == "repeat":
            self.metrics.record(umo, "repeat", "duplicate")
        elif d.delay:
            self.metrics.record(umo, "views", d.action)
            gate = asyncio.Event()
            self.pending[umo] = gate
            event.set_extra("_xh_gate", gate)
        elif d.reason:
            self.metrics.record(umo, "skipped", d.reason)

    def begin(self, event, quote):
        """Cheap first pass before passive image I/O. Direct wakes never wait on a planner."""
        umo = event.unified_msg_origin
        if event.get_extra("_xh_generation", None) is not None:
            return  # The same event may pass through the hook twice.
        if not self.enabled(event):
            self.cancel(umo)
            self.windows.pop(umo, None)
            return
        sender = str(event.get_sender_id() or "")
        me = str(event.get_self_id())
        if not sender or sender == me:
            return
        room = self.rooms.setdefault(umo, Room())
        now = time.monotonic()
        chain = event.get_messages()
        text = " ".join(c.text for c in chain if isinstance(c, Comp.Plain)).strip()
        at_me = any(isinstance(c, Comp.At) and str(c.qq) == me for c in chain)
        at_all = any(
            isinstance(c, Comp.AtAll) or (isinstance(c, Comp.At) and str(c.qq) == "all")
            for c in chain
        )
        quoted = any(
            isinstance(c, Comp.Reply) and str(c.sender_id) == me for c in chain
        )
        quoting_other = any(
            isinstance(c, Comp.Reply) and str(c.sender_id) != me for c in chain
        )
        other = not (at_me or quoted) and (
            any(isinstance(c, (Comp.At, Comp.AtAll)) for c in chain) or quoting_other
        )
        media = any(
            not isinstance(c, (Comp.At, Comp.Plain, Comp.Reply, Comp.Face))
            for c in chain
        )
        direct = bool(at_me or quoted or (event.is_at_or_wake_command and not other))
        mid = str(getattr(getattr(event, "message_obj", None), "message_id", "") or "")
        # A redelivery must not cancel its original pending draft. Some adapters
        # reuse an ID on edits, so require the same visible contents as well.
        if not (direct or other) and room.redelivered(mid, sender, text, now):
            self._store(event, Decision(reason="duplicate"))
            return
        prev_line = room.lines[-1] if room.lines else None
        supplement = bool(
            umo in self.pending
            and prev_line
            and prev_line.sender == sender
            and now - prev_line.at <= 18
            and prev_line.visible
            and not (other or direct or media)
        )
        noise = not (direct or other or media) and bool(LAUGH.fullmatch(compact(text)))
        # A short aside already being drafted in a lively chat need not lose
        # its place to every interjection. Interrupt immediately for directed
        # turns, topic changes, or real answers to outstanding questions.
        active = self.busy_draft.get(umo)
        if active and not (
            direct or other or media or noise or supplement or text.startswith("/")
        ):
            gate, subject, until, left = active
            if (
                subject
                and topic(text) == subject
                and left > 0
                and now < until
                and not event.get_extra("handlers_parsed_params", {})
                and not contains(
                    compact(text), ("小绘", "星绘", "机器人", "闭嘴", "别说", "别回")
                )
                and not question(text)
                and len(text) < 60
            ):
                self.busy_draft[umo] = (gate, subject, until, left - 1)
                self.metrics.record(umo, "observed")
                room.observe(
                    text,
                    sender,
                    now,
                    mid=mid,
                    cooldown=self.cooldown,
                    hourly=self.hourly,
                    view_rate=0,
                )
                return
        if not noise:
            self.cancel(umo, "pause" if supplement else "superseded")
            room.generation += 1
        event.set_extra("_xh_generation", room.generation)
        if text.startswith("/") or event.get_extra("handlers_parsed_params", {}):
            room.interrupt(now, sender)
            self.windows.pop(umo, None)
            return
        if at_all and not at_me:
            room.interrupt(now, sender)
            self.windows.pop(umo, None)
            event.should_call_llm(True)
            return
        self.metrics.record(umo, "observed")
        if at_me:
            event.set_extra("_xh_invited", quoting_other or not quoted)
        # Someone re-quoting us while an identical implicit search is still running.
        in_flight = self.inflight.get(umo)
        if in_flight:
            user, fingerprint, until = in_flight
            if now >= until:
                self.inflight.pop(umo, None)
            elif (
                sender == user
                and not other
                and not media
                and semantic_text(text) == fingerprint
            ):
                self._store(event, Decision("repeat"))
                return
        prev = self.windows.pop(umo, None)
        intent = "stop"
        if (
            prev
            and not direct
            and now >= room.quiet_until
            and self.window_seconds
            and self.window_turns
        ):
            intent = prev.classify(
                sender,
                text,
                now,
                self.window_seconds,
                directed_elsewhere=other,
                media=media,
                allow_review=self.planner.mode != "local",
            )
            if intent == "ignore":
                self.windows[umo] = prev
        continuing = intent in ("continue", "quiet", "review")
        if (
            prev
            and (continuing or direct)
            and sender == prev.sender
            and not other
            and now - prev.opened <= self.window_seconds
        ):
            event.set_extra("_xh_praise", is_praise(text))
        media_type, summary = shared_content(chain)
        if summary:
            event.set_extra("_xh_shared", summary)
        reply = next((c for c in chain if isinstance(c, Comp.Reply)), None)
        if not (direct or continuing or other) and any(
            isinstance(c, getattr(Comp, "Image", ())) for c in chain
        ):
            # Wait for the native description. A new photo starts its own turn.
            event.set_extra("_xh_image_candidate", (text, mid))
            return
        d = room.observe(
            text,
            sender,
            now,
            direct=direct or continuing,
            quoted_bot=quoted,
            other=other,
            attachment=media,
            media=media_type,
            preview=summary,
            mid=mid,
            quote=quote,
            quote_id=str(getattr(reply, "id", "") or ""),
            quote_sender=str(getattr(reply, "sender_id", "") or ""),
            cooldown=self.cooldown,
            hourly=self.hourly,
            view_rate=self.view_rate,
            supplement=supplement,
        )
        if intent == "quiet" and not direct:
            d = Decision("mute")
        if prev and intent in ("continue", "review") and d.action == "direct":
            d = replace(d, action="followup")
            event.set_extra("_xh_previous", prev)
            event.set_extra("_xh_review", intent == "review")
        self._store(event, d)

    def observe_image(self, event, caption):
        pending = event.get_extra("_xh_image_candidate", None)
        if not pending or not self.enabled(event):
            return
        umo = event.unified_msg_origin
        room = self.rooms[umo]
        if event.get_extra("_xh_generation") != room.generation:
            self.metrics.record(umo, "skipped", "stale")
            return
        text, mid = pending
        event.set_extra("_xh_image_candidate", None)
        if not caption and not text:
            room.interrupt(time.monotonic(), str(event.get_sender_id()))
            self.metrics.record(umo, "skipped", "no_caption")
            return
        captions = event.get_extra("_xh_image_captions", ()) or (
            (caption,) if caption else ()
        )
        event.set_extra("_xh_image_captions", None)
        d = room.observe(
            text,
            str(event.get_sender_id()),
            time.monotonic(),
            attachment=True,
            media="image",
            captions=captions,
            mid=mid,
            cooldown=self.cooldown,
            hourly=self.hourly,
            view_rate=self.view_rate,
        )
        self._store(event, d)

    async def allowed(self, event):
        return (
            self.enabled(event)
            and not event.is_stopped()
            and not event.get_result()
            and not getattr(event, "_has_send_oper", False)
            and await session_allows(self.context, event, PLUGIN)
        )

    def delivered(self, event, text):
        """Only a delivered direct reply opens a window, never a background draft."""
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
        """Follow-ups are ordinary turns on the current session, not ambient generations."""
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
        try:
            if not await self.context.get_current_chat_provider_id(umo=umo):
                return None
        except Exception:  # noqa: BLE001 - provider lookup errors close this turn.
            self.metrics.record(umo, "skipped", "no_provider")
            return None
        room = self.rooms[umo]
        if event.get_extra("_xh_review", False):
            subject = topic(event.message_str)
            if (
                room.last_bot > prev.opened
                or (subject and prev.subject and subject != prev.subject)
                or time.monotonic() - prev.opened > self.window_seconds
                or event.get_extra("_xh_generation") != room.generation
            ):
                self.metrics.record(umo, "skipped", "stale")
                return None
            last = room.recent_replies[-1] if room.recent_replies else ""
            state = f"小绘上句：{last}\n原发言者接着说：{event.message_str[:160]}"
            verdict = await self.planner.choose(
                umo, state, followup=True, default="pass"
            )
            _judged(event, verdict)
            if verdict.action != "continue":
                self.metrics.record(umo, "skipped", verdict.reason or "pass")
                return None
        manager = self.context.conversation_manager
        cid = await manager.get_curr_conversation_id(umo)
        if not cid or prev.cid and cid != prev.cid:
            self.metrics.record(umo, "skipped", "no_context")
            return None
        conversation = await manager.get_conversation(umo, cid)
        if not conversation or not await self.allowed(event):
            return None
        now = time.monotonic()
        if (
            self.closed
            or now < room.quiet_until
            or now - prev.opened > self.window_seconds
            or room.last_bot > prev.opened
            or event.get_extra("_xh_generation") != room.generation
        ):
            self.metrics.record(umo, "skipped", "stale")
            return None
        room.counters["continued"] += 1
        fingerprint = semantic_text(
            " ".join(c.text for c in event.get_messages() if isinstance(c, Comp.Plain))
        )
        if fingerprint:
            marker = (prev.sender, fingerprint, now + 45)
            self.inflight[umo] = marker
            event.set_extra("_xh_inflight", marker)
        return event.request_llm(
            prompt=event.message_str,
            conversation=conversation,
            session_id=event.session_id,
        )

    def finish_followup(self, event):
        umo = event.unified_msg_origin
        marker = event.get_extra("_xh_inflight", None)
        if marker and self.inflight.get(umo) == marker:
            self.inflight.pop(umo, None)

    def hint(self, event, text):
        room = self.rooms.get(event.unified_msg_origin)
        praise = event.get_extra("_xh_praise", False)
        return conversation_hint(
            text,
            praise=praise,
            invited=event.get_extra("_xh_invited", False),
            available=not room
            or time.monotonic() >= (room.praise_until if praise else room.theme_until),
        )

    async def reply(self, event):
        d = event.get_extra("_xh_decision", None)
        if not d or self.closed:
            return ""
        umo = event.unified_msg_origin
        room = self.rooms[umo]
        if d.action == "summon":
            return (
                room.greeting(event.message_str or "")
                if await self.allowed(event)
                else ""
            )
        gate = event.get_extra("_xh_gate", None)
        if not d.delay or not gate or gate.is_set():
            return ""

        def skip(reason):
            event.set_extra("_xh_review_skip", reason)
            self.metrics.record(umo, "skipped", reason)
            return ""

        async def interrupted(seconds):
            began = time.monotonic()
            try:
                await asyncio.wait_for(gate.wait(), timeout=seconds)
                return True
            except asyncio.TimeoutError:
                return gate.is_set() or not await self.allowed(event)
            finally:
                mark(event, "views", elapsed(began), add=True)

        drafting = None
        try:
            pid = str(self.cfg.get("chime_provider_id", "") or "").strip()
            if not pid:
                return skip("no_provider")
            if not self.initiative or event.get_result() or event.is_stopped():
                return skip("pass")
            if await interrupted(d.delay):
                return "" if gate.is_set() else skip("not_allowed")
            if not self.cfg.get("allow_independent_chime", False):
                current = await self.context.get_current_chat_provider_id(umo=umo)
                if pid != current:
                    return skip("misconfigured")
            if gate.is_set():
                return ""
            now = time.monotonic()
            if why := room.blocker(now, self.cooldown, self.hourly):
                return skip(why)
            prompt = room.prompt(d, now)
            if not prompt:
                return skip("no_context")
            if self.glossary:
                terms = self.glossary(umo, prompt)
                if terms:
                    prompt = terms + "\n" + prompt
            # Previous bot replies are local echo checks, never ambient evidence.
            scene = "大家正聊得起劲，留点空隙。" if d.busy else "群里刚静了一会儿。"
            verdict = await self.planner.choose(
                umo, scene + "\n" + prompt, default=self.planner.default_action(d)
            )
            _judged(event, verdict, "再等一等" if verdict.action == "wait" else "")
            if gate.is_set():
                return ""
            if verdict.action == "pass":
                return skip(verdict.reason or "pass")
            if verdict.action == "wait" and await interrupted(8):
                return "" if gate.is_set() else skip("not_allowed")
            # Attention and willingness to speak are independent. A busy room
            # needs more evidence, not a permanent veto.
            threshold = 0.88 - 0.65 * self.initiative + (0.18 if d.busy else 0)
            if d.score < threshold or (
                d.busy and random.random() > self.initiative * 0.65
            ):
                return skip("pass")
            if not await self.allowed(event) or gate.is_set():
                return ""
            if not self.cfg.get(
                "allow_independent_chime", False
            ) and pid != await self.context.get_current_chat_provider_id(umo=umo):
                return skip("misconfigured")
            if gate.is_set():
                return ""
            now = time.monotonic()
            if why := room.blocker(now, self.cooldown, self.hourly):
                return skip(why)
            room.attempts.append(now)
            if d.busy and d.action not in ("unanswered", "care") and room.lines:
                self.busy_draft[umo] = (gate, room.lines[-1].topic, now + 12, 2)
            if d.threads:
                room.last_bridge = now
            room.counters["requests"] += 1
            self.metrics.record(umo, "requests", d.action)
            angle = ANGLES["react" if verdict.action == "wait" else verdict.action]
            subject = prompt.splitlines()[-1] if now >= room.theme_until else ""
            system = chime_instruction(d, subject=subject) + scene + angle
            event.set_extra("_xh_review_prompt", prompt)
            event.set_extra("_xh_review_system", system)
            event.set_extra("_xh_review_angle", angle)
            drafting = time.monotonic()
            result = await asyncio.wait_for(
                self.context.llm_generate(
                    chat_provider_id=pid,
                    system_prompt=system,
                    prompt=prompt,
                    contexts=[],
                    persist=False,
                ),
                timeout=28,
            )
            mark(event, "requests", elapsed(drafting), tokens=cost(result))
            drafting = None
            draft = result.completion_text or ""
            event.set_extra("_xh_review_draft", draft)
            if not await self.allowed(event) or gate.is_set():
                return ""
            text = sanitize_casual_reply(draft)
            originals = [
                part
                for line in list(room.lines)[-5:]
                for part in (line.text, line.preview, line.reference, *line.captions)
                if part
            ] + list(room.recent_replies)
            if text and is_echo(text, originals):
                event.set_extra("_xh_review_skip", "echo")
                self.metrics.record(umo, "repeat", "echo")
                return ""
            return accept_chime(text, d.allow_joke) or skip("skip")
        except Exception as exc:  # noqa: BLE001 - optional drafts fail closed.
            logger.warning(f"[XiaohuiCore] Optional reply failed: {type(exc).__name__}")
            if drafting is not None:
                mark(event, "requests", elapsed(drafting), fault=blame(exc))
            return skip("timeout" if isinstance(exc, asyncio.TimeoutError) else "error")
        finally:
            if self.pending.get(umo) is gate:
                self.pending.pop(umo, None)
                self.busy_draft.pop(umo, None)

    def sent(self, umo, text):
        if umo in self.rooms:
            self.cancel(umo, "answered")
            self.rooms[umo].said(time.monotonic(), text)
