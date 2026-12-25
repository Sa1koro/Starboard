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
from .chime import PendingChime
from .compat import session_allows
from .followup import ReplyWindow, is_praise, select_window, shared_words
from .observatory import PLUGIN, Observatory
from .planner import ANGLES, Planner, bounded_rate, conversation_hint
from .router import sanitize_casual_reply
from .social import (
    SENSITIVE,
    LAUGH,
    WRAP,
    Decision,
    Room,
    accept_chime,
    chime_instruction,
    compact,
    topic,
)
from .trace import blame, elapsed, mark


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
        self.pending: dict[str, PendingChime] = {}
        self.windows: dict[str, list[ReplyWindow]] = {}
        self.inflight: dict[tuple[str, str], tuple[str, float]] = {}
        self.cooldown = max(60, int(cfg.get("chime_cooldown_seconds", 720)))
        self.hourly = max(0, min(20, int(cfg.get("chime_hourly_limit", 2))))
        self.view_rate = bounded_rate(cfg.get("observation_rate", 70))
        self.initiative = bounded_rate(cfg.get("initiative", 60))
        self.window_seconds = min(180, max(0, int(cfg.get("followup_seconds", 90))))
        self.window_turns = min(5, max(0, int(cfg.get("followup_turns", 2))))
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
        if gate and not gate.is_set():
            gate.reason = reason
            gate.set()
            self.metrics.record(umo, "cancelled", reason)

    def close(self):
        self.closed = True
        self.windows.clear()
        self.inflight.clear()
        for key in list(self.pending):
            self.cancel(key, "stopped")

    def _store(self, event, d, *, source=None):
        umo = event.unified_msg_origin
        room = self.rooms[umo]
        if d.delay and umo in self.pending:
            d = Decision(reason="occupied")
        room.counters[d.action] += 1
        event.set_extra("_xh_decision", d)
        if d.action in ("repeat", "mute", "nod", "summon") or (
            d.reason == "other" and event.is_at_or_wake_command
        ):
            # Prevent the default request, not other plugins.
            event.should_call_llm(True)
        if d.action in ("mute", "hush_reply"):
            self.windows.pop(umo, None)
            self.cancel(umo, "mute")
            self.metrics.record(umo, "muted", "mute")
        elif d.action == "repeat":
            self.metrics.record(umo, "repeat", "duplicate")
        elif d.delay:
            self.metrics.record(umo, "views", d.action)
            # Freeze the target now. A different topic may be last when the wait ends.
            source = source or room
            gate = PendingChime(source.lines[-1], source.prompt(d, time.monotonic()))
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
            self.cancel(umo, "not_allowed")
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
        gate = self.pending.get(umo)
        plain = compact(text)
        noise = not (direct or other or media) and bool(LAUGH.fullmatch(plain))
        command = text.startswith("/") or event.get_extra("handlers_parsed_params", {})
        reply = next((c for c in chain if isinstance(c, Comp.Reply)), None)
        quote_id = str(getattr(reply, "id", "") or "")
        supplement = False
        if gate and not gate.judging and now - gate.target.at > 90:
            self.cancel(umo, "stale")
            gate = None
        if gate and not noise:
            owner = gate.target.sender == sender
            answers_target = bool(quote_id and quote_id == gate.target.mid)
            supplement = (
                owner and not (gate.judging or direct or other or command or media)
                and now - gate.target.at <= 18 and gate.distance == 0
            )
            if direct and (answers_target or (owner and semantic_text(text) == semantic_text(gate.target.text))):
                self.cancel(umo, "answered")
            elif owner and not other and re.search(
                r"^(?:算了|不用了|别回了?|不用回了?|不问了|解决了|知道了)$", plain
            ):
                self.cancel(umo, "withdrawn")
            elif supplement:
                self.cancel(umo, "pause")
            elif not gate.judging and answers_target:
                self.cancel(umo, "answered")
            else:
                gate.distance += 1
                # Never turn a private direction to another member into ambient evidence.
                if text and not (command or direct or other or SENSITIVE.search(text)):
                    related = owner or bool(shared_words(text, gate.target.content))
                    if related or (not question(text) and not topic(text)):
                        label = "原发言人" if owner else "其他群友"
                        gate.updates.append(f"{label}：{text[:120]}")
                elif answers_target and not (command or direct or SENSITIVE.search(text)):
                    # Preserve the reference without forwarding a member's directed text.
                    gate.updates.append("有群友引用原话接话，内容未知。")

        if not noise:
            room.generation += 1
        event.set_extra("_xh_generation", room.generation)
        windows = self.windows.get(umo, [])
        windows[:] = [w for w in windows if now - w.opened <= self.window_seconds]
        if command or (at_all and not at_me):
            room.interrupt(now, sender)
            windows[:] = [w for w in windows if not w.includes(sender)]
            if not command:
                event.should_call_llm(True)
            return
        self.metrics.record(umo, "observed")
        if at_me:
            event.set_extra("_xh_invited", quoting_other or not quoted)
        # Someone re-quoting us while an identical implicit search is still running.
        key = (umo, sender)
        in_flight = self.inflight.get(key)
        if in_flight:
            fingerprint, until = in_flight
            if now >= until:
                self.inflight.pop(key, None)
            elif not other and not media and semantic_text(text) == fingerprint:
                self._store(event, Decision("repeat"))
                return
        prev, intent = None, "stop"
        if windows and not (direct or other or media) and now >= room.quiet_until:
            prev, intent = select_window(
                windows, sender, text, now, self.window_seconds,
                review=self.planner.mode != "local", turn=room.generation,
            )
        continuing = intent in ("continue", "quiet", "review")
        if direct or continuing:
            event.set_extra("_xh_praise", is_praise(text) and any(w.includes(sender) for w in windows))
        if not (other or direct or continuing) and WRAP.search(plain):
            windows[:] = [w for w in windows if not w.includes(sender)]
        if prev:
            gap = max(0, room.generation - prev.turn - 1)
            event.set_extra("_xh_gap", gap)
            event.set_extra("_xh_join", not prev.includes(sender))
            event.set_extra("_xh_asides", [
                line.text[:100] for line in list(room.lines)[-min(4, gap):]
                if gap and line.at > prev.opened and line.text
            ])
        media_type, summary = shared_content(chain)
        if summary:
            event.set_extra("_xh_shared", summary)
        if not (direct or continuing or other) and any(
            isinstance(c, getattr(Comp, "Image", ())) for c in chain
        ):
            # Wait for the native description. A new photo starts its own turn.
            room.interrupt(now, sender)
            event.set_extra("_xh_image_candidate", (text, mid, room.lines[-1]))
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
            quote_id=quote_id,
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

    async def prepare_reply(self, event):
        """The AstrBot runner reads enable_streaming before on_llm_request."""
        target = self.cfg.get("non_streaming_provider_id")
        decision = event.get_extra("_xh_decision", None)
        if not target or not decision or decision.action not in ("direct", "followup", "hush_reply"):
            return
        provider = event.get_extra("selected_provider", None)
        if not provider:
            try:
                provider = await self.context.get_current_chat_provider_id(
                    umo=event.unified_msg_origin
                )
            except Exception as exc:  # noqa: BLE001 - leave selection to the host.
                logger.warning(f"[XiaohuiCore] Provider lookup failed: {type(exc).__name__}")
                return
        if provider == target:
            event.set_extra("enable_streaming", False)

    def observe_image(self, event, caption):
        pending = event.get_extra("_xh_image_candidate", None)
        if not pending or not self.enabled(event):
            return
        umo = event.unified_msg_origin
        room = self.rooms[umo]
        text, mid, placeholder = pending
        event.set_extra("_xh_image_candidate", None)
        distance = room.generation - event.get_extra("_xh_generation")
        latest = next((line for line in reversed(room.lines) if line.sender == placeholder.sender), None)
        if latest is not placeholder or distance > 6 or time.monotonic() - placeholder.at > 60:
            self.metrics.record(umo, "skipped", "stale")
            return
        if not caption and not text:
            self.metrics.record(umo, "skipped", "no_caption")
            return
        captions = event.get_extra("_xh_image_captions", ()) or (
            (caption,) if caption else ()
        )
        event.set_extra("_xh_image_captions", None)
        # Evaluate the image in its original position. Keep later messages in order.
        index = next(i for i, line in enumerate(room.lines) if line is placeholder)
        history = room.lines.copy()
        while len(history) > index:
            history.pop()
        snapshot = replace(room, lines=history)
        d = snapshot.observe(
            text,
            placeholder.sender,
            placeholder.at,
            attachment=True,
            media="image",
            captions=captions,
            mid=mid,
            cooldown=self.cooldown,
            hourly=self.hourly,
            view_rate=self.view_rate,
        )
        room.lines[index] = snapshot.lines[-1]
        self._store(event, d, source=snapshot)
        gate = event.get_extra("_xh_gate", None)
        if gate:
            gate.distance = distance

    async def allowed(self, event):
        return (
            self.enabled(event)
            and not event.is_stopped()
            and not event.get_result()
            and not getattr(event, "_has_send_oper", False)
            and await session_allows(self.context, event, PLUGIN)
        )

    def delivered(self, event, text, *, chime=False):
        """Only the send callback can open a window for the original speaker."""
        umo = event.unified_msg_origin
        self.sent(umo, text)
        d = event.get_extra("_xh_decision", None)
        if (
            not d
            or not (chime or d.action in ("direct", "followup", "summon"))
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
        cid = event.get_extra("_xh_dialog_cid", "")
        if cid is None or (not cid and d.action != "summon" and not chime):
            return
        windows = self.windows.setdefault(umo, [])
        windows[:] = [w for w in windows if w is not prior and w.cid == cid]
        if left <= 0:
            return
        sender = str(event.get_sender_id())
        members = prior.members | {prior.sender} if prior else frozenset()
        windows.append(ReplyWindow(
            str(event.get_sender_id()),
            cid,
            now,
            left,
            bool(re.search(r"[?？吗呢么嘛][。！…~～\s]*$", text)),
            topic(event.message_str or "") or topic(text),
            chime=text[:240] if chime or d.action == "summon" else "",
            reply=text[:320],
            question_text=(event.message_str or "")[:160],
            members=members | {sender},
            turn=self.rooms[umo].generation,
        ))
        del windows[:-8]

    async def request_followup(self, event):
        """Follow-ups are ordinary turns on the current session, not ambient generations."""
        prev = event.get_extra("_xh_previous", None)
        if not prev:
            return None
        umo = event.unified_msg_origin

        def skip(reason):
            event.set_extra("_xh_followup_skip", reason)
            self.metrics.record(umo, "skipped", reason)

        if not await self.allowed(event):
            return skip("not_allowed")
        sender = str(event.get_sender_id())
        if not event.message_str or not sender:
            return skip("other")
        if (
            self.context.get_config(umo=umo)
            .get("provider_settings", {})
            .get("wake_prefix")
        ):
            return skip("wake_prefix")
        try:
            if not await self.context.get_current_chat_provider_id(umo=umo):
                return skip("no_chat")
        except Exception:  # noqa: BLE001 - provider lookup errors close this turn.
            return skip("no_chat")
        room = self.rooms[umo]
        manager = self.context.conversation_manager
        cid = await manager.get_curr_conversation_id(umo)
        if (cid or "") != prev.cid:
            return skip("no_context")

        def stale():
            return (
                self.closed
                or time.monotonic() < room.quiet_until
                or time.monotonic() - prev.opened > self.window_seconds
                or not any(w is prev for w in self.windows.get(umo, ()))
            )

        if stale():
            return skip("stale")
        if event.get_extra("_xh_review", False):
            side = "\n".join(event.get_extra("_xh_asides", []))
            state = prev.context(sender)
            if side:
                state += f"\n中间的群聊（可能无关）：\n{side}"
            state += f"\n当前发言：{event.message_str[:160]}"
            verdict = await self.planner.choose(
                umo, state, followup=True, default="pass"
            )
            _judged(event, verdict, "接着聊" if verdict.action == "continue" else "")
            if verdict.action != "continue":
                return skip(verdict.reason or "followup_pass")
            if (cid or "") != (await manager.get_curr_conversation_id(umo) or ""):
                return skip("no_context")
        if not cid:
            # An explicit, unbound AstrBot request skips both persona and history.
            # Create the first conversation only once the user actually replies.
            if not prev.chime or not await self.allowed(event):
                return skip("not_allowed")
            if stale():
                return skip("stale")
            cid = await manager.new_conversation(umo)
        conversation = await manager.get_conversation(umo, cid)
        if not conversation or cid != await manager.get_curr_conversation_id(umo):
            return skip("no_context")
        if not await self.allowed(event):
            return skip("not_allowed")
        if stale():
            return skip("stale")
        now = time.monotonic()
        room.counters["continued"] += 1
        fingerprint = semantic_text(
            " ".join(c.text for c in event.get_messages() if isinstance(c, Comp.Plain))
        )
        if fingerprint:
            marker = (fingerprint, now + 45)
            self.inflight[umo, sender] = marker
            event.set_extra("_xh_inflight", marker)
        return event.request_llm(
            prompt=event.message_str,
            conversation=conversation,
            session_id=event.session_id,
        )

    def finish_followup(self, event):
        umo = event.unified_msg_origin
        marker = event.get_extra("_xh_inflight", None)
        key = (umo, str(event.get_sender_id()))
        if marker and self.inflight.get(key) == marker:
            self.inflight.pop(key, None)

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

    async def reply(self, event, *, review=None):
        """Keep the veto live through the last asynchronous step before sending."""
        gate = event.get_extra("_xh_gate", None)
        umo = event.unified_msg_origin
        try:
            text = await self._reply(event, gate)
            if text and self.window_seconds and self.window_turns:
                # A side comment doesn't go through on_llm_request. Pin it to
                # the selected conversation before it can leave the plugin.
                manager = getattr(self.context, "conversation_manager", None)
                if manager:
                    try:
                        cid = await manager.get_curr_conversation_id(umo)
                        event.set_extra("_xh_dialog_cid", cid or "")
                    except Exception:  # noqa: BLE001 - a lookup failure disables the follow-up.
                        event.set_extra("_xh_dialog_cid", None)
                if gate and gate.is_set():
                    text = ""
            if text and gate and (gate.distance or gate.target.captions):
                event.set_extra("_xh_quote_target", gate.target.mid)
            if review:
                await review(event, text)
                if text and gate and gate.is_set():
                    await review(event, "")
                    return ""
            if text and gate:
                if gate.distance:
                    event.set_extra("_xh_quote_target", gate.target.mid)
                if gate.is_set() or not await self.allowed(event) or gate.is_set():
                    if not gate.is_set():
                        self.cancel(umo, "not_allowed")
                    if review:
                        await review(event, "")
                    return ""
            return text
        finally:
            if gate and self.pending.get(umo) is gate:
                self.pending.pop(umo, None)

    async def _reply(self, event, gate):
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
            gate.judging = True
            prompt = gate.prompt
            if not prompt:
                return skip("no_context")
            if self.glossary:
                terms = self.glossary(umo, prompt)
                if terms:
                    prompt = terms + "\n" + prompt
            # Previous bot replies are local echo checks, never ambient evidence.
            scene = "大家正聊得起劲，留点空隙。" if d.busy else "群里刚静了一会儿。"
            judging = time.monotonic()
            verdict = await gate.run(
                self.planner.choose(
                    umo, scene + "\n" + prompt, default=self.planner.default_action(d)
                )
            )
            if verdict is None:
                if self.planner.mode != "local":
                    mark(event, "planner", elapsed(judging), note="判断中撤销")
                return ""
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
            async with asyncio.timeout(28):
                await gate.run(
                    gate.generate(
                        self.context, pid, prompt, system,
                        streaming=pid != self.cfg.get("non_streaming_provider_id"),
                    )
                )
            mark(event, "requests", elapsed(drafting), tokens=gate.tokens)
            drafting = None
            if gate.is_set() or not gate.complete:
                return ""
            if not await self.allowed(event):
                return skip("not_allowed")
            if gate.is_set():
                return ""
            text = sanitize_casual_reply(gate.draft)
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
            text = accept_chime(text, d.allow_joke)
            if not text:
                return skip("skip")
            if gate.updates and self.planner.mode != "local":
                notes = "\n".join(gate.updates)
                state = f"原对话：\n{prompt}\n草稿：{text}\n后来：\n{notes}"
                check = await gate.run(self.planner.choose(umo, state, check=True))
                if not check or gate.is_set():
                    return ""
                # A busy or unavailable planner cannot veto a finished, valid reply.
                reason = "按原消息发送" if check.action == "send" else "已有回答或前提改变"
                if check.reason:
                    reason = "复核暂不可用，按本地结果处理"
                mark(event, "recheck", check.ms or 0, tokens=check.tokens, note=reason, fault=check.fault)
                if check.action == "pass" and not check.reason:
                    return skip("resolved")
            return text
        except Exception as exc:  # noqa: BLE001 - optional drafts fail closed.
            logger.warning(f"[XiaohuiCore] Optional reply failed: {type(exc).__name__}")
            if drafting is not None:
                mark(event, "requests", elapsed(drafting), tokens=gate.tokens, fault=blame(exc))
            return skip("timeout" if isinstance(exc, asyncio.TimeoutError) else "error")
        finally:
            if gate.draft:
                event.set_extra("_xh_review_draft", gate.draft)

    def sent(self, umo, text):
        if umo in self.rooms:
            gate = self.pending.get(umo)
            if gate and not gate.judging:
                # Respect the 45-second pause before requesting a new draft.
                self.cancel(umo, "cooldown")
            elif gate:
                gate.distance += 1
                gate.updates.append(f"小绘刚发过：{text[:120]}")
            self.rooms[umo].said(time.monotonic(), text)
