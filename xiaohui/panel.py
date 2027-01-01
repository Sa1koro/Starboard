"""Read models for the Starboard panel: rooms, group memory and the lore library.

Three POST endpoints, each a small action router like the review endpoint:

    panel   boot (snapshot plus what the overview page needs), counts, records, summary, names,
            look, shade, drafts, draft
    lore    overview, entries, entry, aliases, probe
    memory  members, digests, glossary, forget (registered only while review is on)

Chat-derived text follows the review opt-in: a permitted reviewer and a room in
review_groups. Counts and the bundled lore library are open to any signed-in
dashboard user. Nothing here calls a model.

The panel page runs in a sandboxed frame with no storage of its own, so what an
account chose or left unfinished is kept here, in starboard_panel.json: the room
look, lights on or off, and review feedback typed but not yet saved.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from .memory import _description
from .observatory import PLUGIN, search_available
from .retrieval import SOURCES, source_label
from .review import activity_page, scrub
from .status import RESTING

LOOKS = ("paper", "lobby", "tablet")
SHADES = ("light", "dark")
NOTES = "星绘诊疗笔记(主观记忆)"
DENIED = "当前账号未获审阅权限或功能未开启"
_KINDS = ("chime", "direct", "followup", "silent")
# A record that entered the candidate path leaves this stage, even when nothing is sent.
_IDLE = "旁听"
# Nicknames handed to the page for one room, newest first.
_NAMES = 400
# Unsaved review drafts kept for one account. The oldest go first.
_DRAFTS = 20


def _int(body, key, default, lo, hi):
    value = body.get(key, default)
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("数字超出范围")
    return value


def _text(body, key, limit):
    value = body.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{key} 最多 {limit} 字")
    return value.strip()


def _body(content):
    """Chunk text without its `【category | title | section】` header line."""
    return content.partition("\n")[2] or content


class Panel:
    def __init__(self, plugin):
        self.plugin = plugin
        self.prefs = Path(plugin.data_dir) / "starboard_panel.json"
        self._prefs_lock = threading.Lock()
        # Handles for members and notes are only valid while this process runs,
        # so an account id cannot be recovered from one by guessing.
        self._salt = secrets.token_bytes(16)
        self._library = None

    def register(self, context):
        routes = [
            ("panel", self.panel_api, "星空板面板"),
            ("lore", self.lore_api, "星空板设定库"),
        ]
        if self.store:
            # Like the review route, group memory has no address while review is off.
            routes.append(("memory", self.memory_api, "星空板群记忆"))
        for name, handler, desc in routes:
            context.register_web_api(f"/{PLUGIN}/{name}", handler, ["POST"], desc)

    async def panel_api(self):
        return await self._serve(self.panel)

    async def memory_api(self):
        return await self._serve(self.memory, threaded=True)

    async def lore_api(self):
        return await self._serve(self.lore, threaded=True)

    async def _serve(self, route, threaded=False):
        from astrbot.api.web import json_response, request

        if len(await request.body()) > 32768:
            data = {"ok": False, "error": "请求过长"}
        else:
            body = await request.json()
            if type(body) is not dict or type(body.get("action")) is not str:
                data = {"ok": False, "error": "无效请求"}
            elif threaded:
                data = await asyncio.to_thread(route, request.username, body)
            else:
                data = await route(request.username, body)
        return json_response(data, headers={"Cache-Control": "no-store"})

    # ───────── shared ─────────

    @property
    def store(self):
        store = getattr(getattr(self.plugin, "journal", None), "store", None)
        return store if store is not None and store.enabled else None

    def _tag(self, *parts):
        text = "\x00".join(parts).encode("utf8")
        return hmac.new(self._salt, text, hashlib.sha256).hexdigest()[:16]

    @staticmethod
    def _room(store, db, key):
        """The same boundary as the review endpoint: a known room that is still allowed."""
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{24}", key):
            raise ValueError("群聊不可用")
        room = db.execute("SELECT * FROM rooms WHERE id=?", (key,)).fetchone()
        if not room or not store.allows(room["umo"], room["gid"]):
            raise ValueError("群聊不可用")
        return room

    @staticmethod
    def _guard(work):
        try:
            return {"ok": True, **work()}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except sqlite3.Error:
            return {"ok": False, "error": "数据库暂时不可用，请稍后重试"}

    # ───────── panel: boot, counts, look ─────────

    async def panel(self, username, body):
        action = body["action"]
        if action == "boot":
            return await self.boot(username)
        if action == "summarize":
            store = self.store
            queue = getattr(self.plugin, "digests", None)
            if not store or not store.permitted(username) or not store.memory or not queue:
                return {"ok": False, "error": DENIED}
            from .digest import Room

            def scope():
                with store._db() as db:
                    row = self._room(store, db, body.get("group"))
                    return Room(row["umo"], row["gid"])

            try:
                room = await asyncio.to_thread(scope)
            except (ValueError, sqlite3.Error):
                return {"ok": False, "error": "群聊不可用"}
            if not await queue.allowed(room):
                return {"ok": False, "error": "当前会话没有启用群记忆或模型服务"}
            return {"ok": True, "started": queue.start(room, manual=True)}
        if action == "extension":
            name = body.get("page")
            extensions = getattr(self.plugin, "extensions", {})
            if not isinstance(name, str) or name not in extensions:
                return {"ok": False, "error": DENIED}
            _, extension = extensions[name]
            if not extension.permitted(username):
                return {"ok": False, "error": DENIED}
            return await extension.panel(username, body)
        if action in ("counts", "records", "summary", "names", "drafts", "draft"):
            return await asyncio.to_thread(getattr(self, action), username, body)
        if action == "look":
            return self._guard(lambda: self._save_look(username, body.get("look")))
        if action == "shade":
            return self._guard(lambda: self._save_shade(username, body.get("shade")))
        return {"ok": False, "error": "操作无效"}

    async def boot(self, username):
        plugin = self.plugin
        store = self.store
        permitted = bool(store and store.permitted(username))
        remembers = bool(plugin.cfg.get("enable_group_memory", True))
        # The snapshot numbers rooms by position. Read the same order before anything awaits.
        snapshot = plugin.metrics.snapshot(plugin)
        heard = list(plugin.metrics.groups)
        now = time.monotonic()
        try:
            known, stats, library, mine = await asyncio.to_thread(
                self._stored, store if permitted else None, heard, remembers, username
            )
        except sqlite3.Error:
            known, stats, library, mine = {}, {}, {}, {"look": "", "shade": ""}

        rooms = []
        labels = {umo: f"群 {i}" for i, umo in enumerate(heard, 1)}
        for umo in [*heard, *(u for u in known if u not in labels)]:
            info = known.get(umo, {})
            state = plugin.social.rooms.get(umo)
            digest = info.get("digest", {})
            if digest:
                digest["running"] = umo in plugin.digests.tasks
            rooms.append(
                {
                    "label": labels.get(umo, ""),
                    # "群 2" is renumbered on every restart. The last digits of the
                    # group number tell rooms apart without spelling the number out.
                    "tail": umo.rsplit(":", 1)[-1][-3:],
                    "name": info.get("name", ""),
                    "room": info.get("id", ""),
                    "records": info.get("count", 0),
                    "pending": info.get("pending", 0),
                    "quiet_left": max(0, int(state.quiet_until - now)) if state else 0,
                    "override": plugin.mode_overrides.get(umo, "auto"),
                    "digest_failures": getattr(plugin, "_digest_failures", {}).get(umo, 0),
                    "digest": digest,
                    "memory": stats.get(umo),
                    "chat": await self._chat_provider(umo),
                    "vision": self._vision_provider(umo),
                }
            )

        sources = []
        if plugin.cfg.get("enable_anysearch"):
            order = plugin.cfg.get("search_sources", list(SOURCES))
            for name in search_available(plugin.context, order):
                until, reason = plugin.search_resting.get(name, (0, ""))
                left = int(until - now)
                sources.append(
                    {
                        "label": source_label(name),
                        "resting": RESTING.get(reason, "暂停中") if left > 0 else "",
                        "left": max(0, left),
                    }
                )
        planner = plugin.social.planner
        return {
            "ok": True,
            "snapshot": {**snapshot, "review_enabled": bool(store)},
            "pages": [
                page for page, extension in getattr(self.plugin, "extensions", {}).values()
                if extension.permitted(username)
            ],
            "rooms": rooms,
            "window": {
                "seconds": plugin.social.window_seconds,
                "turns": plugin.social.window_turns,
            },
            "chime": str(plugin.cfg.get("chime_provider_id", "") or "").strip(),
            "planner": {
                "mode": planner.mode,
                "ready": bool(planner.ready),
                "id": getattr(planner, "provider", ""),
            },
            "sources": sources,
            "lore": library,
            "review": {
                "enabled": bool(store),
                "permitted": permitted,
                "retention_days": store.days if store else 0,
            },
            "memory_on": remembers,
            **mine,
        }

    def _stored(self, store, heard, remembers, username):
        """Review rooms by session, memory counts for every session in sight, and the rest on disk."""
        known = {}
        if store:
            with store._db() as db:
                rows = db.execute(
                    """SELECT r.id, r.umo, r.gid, r.label, COUNT(a.id) AS count,
                              COUNT(a.id)-COALESCE(SUM(a.reviewed),0) AS pending
                       FROM rooms r LEFT JOIN activities a ON a.room=r.id
                       GROUP BY r.id ORDER BY MAX(a.at) DESC"""
                ).fetchall()
            for r in rows:
                if store.allows(r["umo"], r["gid"]):
                    # The stored label ends with a short tag that tells same-named groups apart.
                    name = r["label"].removesuffix(f" · {r['id'][:5]}")
                    known[r["umo"]] = {
                        "id": r["id"],
                        "name": name,
                        "count": r["count"],
                        "pending": r["pending"],
                    }
        stats = {}
        if remembers:
            memory = self.plugin.memory
            for umo in dict.fromkeys([*heard, *known]):
                numbers = memory.stats(umo)
                with memory._connect() as db:
                    if queue := getattr(self.plugin, "digests", None):
                        known.setdefault(umo, {})["digest"] = queue.status(db, umo)
                    numbers.update(db.execute(
                        "SELECT (SELECT COUNT(*) FROM member_profiles WHERE umo=?) AS members, "
                        "COUNT(*) AS legacy_facts, COUNT(DISTINCT member_key) AS legacy_members "
                        "FROM member_facts WHERE umo=? AND source_kind='legacy'", (umo, umo)
                    ).fetchone())
                stats[umo] = numbers
        look = self._pref("looks", username)
        shade = self._pref("shades", username)
        mine = {
            "look": look if look in LOOKS else "",
            "shade": shade if shade in SHADES else "",
        }
        return known, stats, self._overview()["stats"], mine

    async def _chat_provider(self, umo):
        try:
            return await self.plugin.context.get_current_chat_provider_id(umo=umo) or ""
        except Exception:  # noqa: BLE001 - host versions raise different provider lookup errors
            return ""

    def _vision_provider(self, umo):
        try:
            config = self.plugin.context.get_config(umo=umo)
            return config.get("provider_ltm_settings", {}).get("image_caption_provider_id") or ""
        except Exception:  # noqa: BLE001 - the host may not know this session yet
            return ""

    def counts(self, username, body):
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}

        def work():
            with store._db() as db:
                key = self._room(store, db, body.get("group"))["id"]
                store._expire(db)
                rows = db.execute(
                    """SELECT kind, stage!=? AS moved, COUNT(*) AS n,
                              COALESCE(SUM(reviewed),0) AS reviewed,
                              COALESCE(SUM(approved),0) AS approved,
                              COALESCE(SUM(reply!=''),0) AS spoke
                       FROM activities WHERE room=? GROUP BY kind, moved""",
                    (_IDLE, key),
                ).fetchall()
                models = [r[0] for r in db.execute(
                    "SELECT DISTINCT model FROM activities WHERE room=? AND model!='' ORDER BY model", (key,)
                )]
            counts = dict.fromkeys(("all", *_KINDS, "near", "idle"), 0)
            totals = dict.fromkeys(("spoke", "reviewed", "approved"), 0)
            for r in rows:
                counts["all"] += r["n"]
                if r["kind"] in _KINDS:
                    counts[r["kind"]] += r["n"]
                if r["kind"] == "silent":
                    counts["near" if r["moved"] else "idle"] += r["n"]
                for name in totals:
                    totals[name] += r[name]
            return {
                "counts": counts, **totals, "models": models,
                "pending": counts["all"] - totals["reviewed"],
            }

        return self._guard(work)

    def records(self, username, body):
        """Same query as review/list, for the two subsets of silent records."""
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}

        def work():
            with store._db() as db:
                key = self._room(store, db, body.get("group"))["id"]
                store._expire(db)
                return activity_page(db, key, body, split=True)

        return self._guard(work)

    def summary(self, username, body):
        """Review scores by kind, model and prompt version, as the review summary
        gives them, but with `silent` split the way the record list is.

        A draft she wrote and withdrew can carry a reply score. It counts under
        `near`, so it is not hidden among records where she only listened.
        """
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}

        def work():
            with store._db() as db:
                key = self._room(store, db, body.get("group"))["id"]
                store._expire(db)
                rows = db.execute(
                    """SELECT CASE WHEN kind!='silent' THEN kind
                                   WHEN stage!=? THEN 'near' ELSE 'idle' END AS side,
                              model, json_extract(detail,'$.prompt_version') AS variant,
                              COUNT(*) AS n, COUNT(NULLIF(decision_score,0)) AS dn,
                              ROUND(AVG(NULLIF(decision_score,0)),2) AS decision,
                              COUNT(NULLIF(reply_score,0)) AS rn,
                              ROUND(AVG(NULLIF(reply_score,0)),2) AS response,
                              SUM(approved) AS approved
                       FROM activities WHERE room=? AND reviewed=1
                       GROUP BY side, model, variant
                       ORDER BY n DESC, MAX(at) DESC LIMIT 100""",
                    (_IDLE, key),
                ).fetchall()
            items = []
            for r in rows:
                item = dict(r)
                item["kind"] = item.pop("side")
                items.append(item)
            return {"items": items}

        return self._guard(work)

    def names(self, username, body):
        """Nicknames this room has seen, newest first.

        The page covers a nickname wherever it is written, also inside a sentence,
        and for that it has to know the names before it meets them.
        """
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}

        def work():
            with store._db() as db:
                room = self._room(store, db, body.get("group"))
                store._expire(db)
                found = [
                    r[0]
                    for r in db.execute(
                        """SELECT nickname FROM activities WHERE room=?
                           GROUP BY nickname ORDER BY MAX(at) DESC LIMIT ?""",
                        (room["id"], _NAMES),
                    )
                ]
            if store.memory is not None:
                with store.memory._connect() as db:
                    found += [
                        r[0]
                        for r in db.execute(
                            """SELECT nickname FROM member_profiles WHERE umo=?
                               ORDER BY updated_at DESC LIMIT ?""",
                            (room["umo"], _NAMES),
                        )
                    ]
            names = dict.fromkeys(filter(None, (scrub(n, 48) for n in found)))
            return {"names": list(names)[:_NAMES]}

        return self._guard(work)

    # ───────── what an account chose or left unfinished ─────────

    def _prefs(self):
        try:
            prefs = json.loads(self.prefs.read_text(encoding="utf8"))
        except (OSError, ValueError):
            return {}
        return prefs if isinstance(prefs, dict) else {}

    def _pref(self, section, username):
        """One account's entry in a section of the file: looks, shades or drafts."""
        entries = self._prefs().get(section)
        if not isinstance(entries, dict) or not isinstance(username, str):
            return None
        return entries.get(username)

    def _looks(self):
        looks = self._prefs().get("looks")
        return looks if isinstance(looks, dict) else {}

    def _keep(self, section, username, change, sorry):
        """Replace one account's entry in a section and write the file back whole.

        A section keeps its accounts in the order they last wrote. Past 64 the one
        idle longest goes, so the file cannot grow with every name that signs in.
        """
        if (
            not isinstance(username, str)
            or not username.strip()
            or username.startswith("api_key:")
        ):
            raise ValueError("请用后台账号登录")
        with self._prefs_lock:
            prefs = self._prefs()
            entries = prefs.get(section)
            if not isinstance(entries, dict):
                entries = {}
            value = change(entries.pop(username, None))
            if value:
                entries[username] = value
            while len(entries) > 64:
                entries.pop(next(iter(entries)))
            prefs[section] = entries
            staged = self.prefs.with_suffix(".tmp")
            try:
                staged.write_text(json.dumps(prefs, ensure_ascii=False), encoding="utf8")
                self._swap(staged, self.prefs)
            except OSError as exc:
                raise ValueError(sorry) from exc

    @staticmethod
    def _swap(staged, target):
        """Put the new file in the place of the old one.

        Windows refuses the swap while any other program has the old file open, even
        for a moment: a virus scanner, a backup tool, an editor. Such a hold is short,
        so try a few more times before telling the page the choice was not kept.
        """
        for pause in (0.02, 0.04, 0.08, None):
            try:
                staged.replace(target)
                return
            except PermissionError:
                if pause is None:
                    raise
                time.sleep(pause)

    def _save_look(self, username, look):
        if look not in LOOKS:
            raise ValueError("没有这套外观")
        self._keep("looks", username, lambda _: look, "外观没有存下来，这次先这样用")
        return {"look": look}

    def _save_shade(self, username, shade):
        """Lights on or off for this account. Empty means: go by the dashboard again."""
        if shade != "" and shade not in SHADES:
            raise ValueError("只有开灯和关灯两种")
        self._keep("shades", username, lambda _: shade, "开关灯没有存下来，这次先这样用")
        return {"shade": shade}

    @staticmethod
    def _draft(given, now):
        """The fields of the review form, held to the limits a saved review has."""
        if type(given) is not dict:
            raise ValueError("草稿无效")
        return {
            "ds": _int(given, "ds", 0, 0, 5),
            "rs": _int(given, "rs", 0, 0, 5),
            "preferred": scrub(_text(given, "preferred", 2400), 2400),
            "note": scrub(_text(given, "note", 800), 800),
            "approved": given.get("approved") is True,
            "revision": _int(given, "revision", 0, 0, 2**53),
            "at": now,
        }

    def drafts(self, username, body):
        """Review feedback this account typed in one room and has not saved yet.

        A draft goes when its record does: deleted, expired or pushed out. It is
        checked here, on the way out, because the records are not this module's.
        """
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}

        def work():
            kept = self._pref("drafts", username)
            kept = kept if isinstance(kept, dict) else {}
            with store._db() as db:
                key = self._room(store, db, body.get("group"))["id"]
                store._expire(db)
                mine = {}
                for slot, value in kept.items():
                    room, _, record = slot.partition("/")
                    if room == key and record.isdigit() and type(value) is dict:
                        mine[int(record)] = value
                alive = set()
                if mine:
                    marks = ",".join("?" for _ in mine)
                    alive = {
                        r[0]
                        for r in db.execute(
                            f"SELECT id FROM activities WHERE room=? AND id IN ({marks})",
                            (key, *mine),
                        )
                    }
            gone = {f"{key}/{record}" for record in mine if record not in alive}
            if gone:
                self._keep(
                    "drafts",
                    username,
                    lambda old: {k: v for k, v in (old or {}).items() if k not in gone},
                    "草稿没有存下来",
                )
            return {"items": {str(i): v for i, v in mine.items() if i in alive}}

        return self._guard(work)

    def draft(self, username, body):
        """Keep one unsaved review, or drop it when `draft` is null."""
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}

        def work():
            record = _int(body, "id", 0, 1, 2**53)
            given = body.get("draft")
            now = time.time()
            value = None if given is None else self._draft(given, now)
            with store._db() as db:
                key = self._room(store, db, body.get("group"))["id"]
                if value and not db.execute(
                    "SELECT 1 FROM activities WHERE room=? AND id=?", (key, record)
                ).fetchone():
                    raise ValueError("记录不存在或已过期")
            slot, oldest = f"{key}/{record}", now - 86400 * store.days

            def change(old):
                # A record lives at most `days`, so a draft older than that has lost its record.
                kept = {
                    k: v
                    for k, v in (old if isinstance(old, dict) else {}).items()
                    if k != slot and type(v) is dict and v.get("at", 0) > oldest
                }
                if value:
                    kept[slot] = value
                while len(kept) > _DRAFTS:
                    kept.pop(next(iter(kept)))
                return kept

            self._keep("drafts", username, change, "草稿没有存下来，先留在这一页里")
            return {"kept": value is not None}

        return self._guard(work)

    # ───────── memory ─────────

    def memory(self, username, body):
        store = self.store
        if not store or not store.permitted(username):
            return {"ok": False, "error": DENIED}
        if store.memory is None:
            return {"ok": False, "error": "群记忆没有打开"}

        def work():
            with store._db() as db:
                room = self._room(store, db, body.get("group"))
            action = body["action"]
            route = {
                "members": self._members,
                "digests": self._digests,
                "glossary": self._glossary,
                "forget": self._change_fact,
                "fact": self._change_fact,
                "experiences": self._experiences,
                "held": self._queue_rows,
                "backlog": self._queue_rows,
                "change": self._change,
            }.get(action)
            if not route:
                raise ValueError("操作无效")
            with store.memory._connect() as db:
                if action in ("forget", "fact", "change"):
                    db.execute("BEGIN IMMEDIATE")
                result = route(db, store.memory, room, body)
            if action == "change" and body.get("section") in ("held", "backlog"):
                self.plugin.background.refresh(store.memory, room["umo"])
            return result

        return self._guard(work)

    def _members(self, db, memory, room, body):
        umo = room["umo"]
        size = _int(body, "size", 12, 1, 50)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        query = _text(body, "q", 100)
        order = {"recent": "updated_at DESC", "most": "msg_count DESC"}.get(
            body.get("sort", "recent")
        )
        if not order:
            raise ValueError("排序方式无效")
        memory._refresh_profiles(db, umo, time.time())
        where = """ FROM member_profiles AS p WHERE umo=? AND
            (instr(lower(nickname),lower(?)) OR instr(lower(notes),lower(?))
             OR EXISTS(SELECT 1 FROM member_aliases a WHERE a.umo=p.umo AND a.member_key=p.member_key
                       AND instr(lower(a.nickname),lower(?))))"""
        args = (umo, query, query, query)
        total = db.execute("SELECT COUNT(*)" + where, args).fetchone()[0]
        known, noted = db.execute(
            "SELECT COUNT(*), COALESCE(SUM(notes!=''),0) FROM member_profiles WHERE umo=?",
            (umo,),
        ).fetchone()
        rows = db.execute(
            """SELECT member_key, nickname, notes, msg_count, updated_at,
                      (SELECT COUNT(*) FROM member_profiles AS q
                       WHERE q.umo=p.umo AND q.msg_count>p.msg_count)+1 AS rank"""
            + where
            + f" ORDER BY {order}, member_key LIMIT ? OFFSET ?",
            (*args, size, offset),
        ).fetchall()
        facts = {r["member_key"]: [] for r in rows}
        aliases = {key: [] for key in facts}
        if rows:
            marks = ",".join("?" for _ in rows)
            for a in db.execute(
                f"SELECT * FROM member_aliases WHERE umo=? AND member_key IN ({marks}) ORDER BY rowid DESC",
                (umo, *facts),
            ):
                aliases[a["member_key"]].append(scrub(a["nickname"], 48))
            for f in db.execute(
                "SELECT f.*, m.ts, m.nickname AS speaker FROM member_facts f "
                "LEFT JOIN group_messages m ON m.umo=f.umo AND m.id=f.source_id AND m.sender_id=f.member_key "
                f"WHERE f.umo=? AND f.member_key IN ({marks}) "
                "ORDER BY f.hits DESC, f.last_batch DESC, f.rowid DESC",
                (umo, *facts),
            ):
                facts[f["member_key"]].append(
                    {
                        "id": self._fact_tag(room, f),
                        "note": scrub(f["note"], 200),
                        "source": f["source_kind"],
                        "evidence": scrub(f["evidence"], 200),
                        "speaker": scrub(f["speaker"], 48),
                        "at": f["ts"],
                        "hidden": bool(f["hidden"]),
                        "excluded": memory.exclude(umo, f["note"]),
                        "kind": f["kind"],
                        "hits": f["hits"],
                        "expires_at": f["expires_at"],
                    }
                )
        return {
            "total": total,
            "known": known,
            "noted": noted,
            "items": [
                {
                    "id": self._tag(room["id"], r["member_key"]),
                    "nickname": scrub(r["nickname"], 48),
                    "aliases": [name for name in aliases[r["member_key"]] if name != scrub(r["nickname"], 48)][:8],
                    "notes": scrub(r["notes"]),
                    "msg_count": r["msg_count"],
                    "updated_at": r["updated_at"],
                    "rank": r["rank"],
                    "facts": facts[r["member_key"]],
                }
                for r in rows
            ],
        }

    def _fact_tag(self, room, row):
        return self._tag(room["id"], row["member_key"], row["note"], row["source_kind"],
                         str(row["last_batch"]), str(row["hidden"]))

    def _change_fact(self, db, memory, room, body):
        """Change only the exact version reviewed, and refresh its prompt projection."""
        umo = room["umo"]
        member, fact = body.get("member"), body.get("fact")
        if not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{16}", value) for value in (member, fact)):
            raise ValueError("无效请求")
        keys = db.execute(
            "SELECT member_key FROM member_profiles WHERE umo=?", (umo,)
        ).fetchall()
        key = next(
            (
                r["member_key"]
                for r in keys
                if hmac.compare_digest(self._tag(room["id"], r["member_key"]), member)
            ),
            None,
        )
        if key is None:
            raise ValueError("这位群友的记录有变化，请刷新后再试")
        notes = db.execute(
            "SELECT rowid, * FROM member_facts WHERE umo=? AND member_key=?", (umo, key)
        ).fetchall()
        row = next(
            (r for r in notes if hmac.compare_digest(self._fact_tag(room, r), fact)), None
        )
        if row is None:
            raise ValueError("这条印象已经不在了，请刷新")
        if body["action"] == "forget":
            db.execute("DELETE FROM member_facts WHERE rowid=?", (row["rowid"],))
        elif body.get("op") in ("hide", "restore"):
            db.execute("UPDATE member_facts SET hidden=? WHERE rowid=?", (body["op"] == "hide", row["rowid"]))
        elif body.get("op") == "confirm":
            note = _description(_text(body, "note", 140), 140)
            if not note or memory.exclude(umo, note) or scrub(note) != note:
                raise ValueError("请输入一条可以用于群记忆的印象")
            try:
                db.execute("UPDATE member_facts SET note=?, source_kind='manual', hidden=0 WHERE rowid=?",
                           (note, row["rowid"]))
            except sqlite3.IntegrityError as exc:
                raise ValueError("已有这条印象") from exc
        else:
            raise ValueError("操作无效")
        memory._refresh_profiles(db, umo, time.time(), {key})
        return {}

    def _digests(self, db, memory, room, body):
        umo = room["umo"]
        size = _int(body, "size", 5, 1, 30)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        total = db.execute(
            "SELECT COUNT(*) FROM group_digests WHERE umo=?", (umo,)
        ).fetchone()[0]
        rows = db.execute(
            "SELECT * FROM group_digests "
            "WHERE umo=? ORDER BY id DESC LIMIT ? OFFSET ?",
            (umo, size, offset),
        )
        return {
            "total": total,
            "items": [
                {
                    "created_at": r["created_at"],
                    "msg_count": r["msg_count"],
                    "digest_text": scrub(r["digest_text"], 400),
                    **self._handle(room, "digests", r, r["digest_text"]),
                    "excluded": memory.exclude(umo, r["digest_text"]),
                }
                for r in rows
            ],
        }

    def _handle(self, room, section, row, text):
        hidden = row["summarized"] == 2 if section in ("held", "backlog") else bool(row["hidden"])
        key = str(row["id"])
        tag = self._tag(room["id"], section, key, text, str(hidden))
        return {"id": key + "." + tag, "hidden": hidden}

    def _queue_rows(self, db, memory, room, body):
        umo = room["umo"]
        section = body["action"]
        state, order = (2, "DESC") if section == "held" else (0, "ASC")
        size = _int(body, "size", 8, 1, 30)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        total = db.execute("SELECT COUNT(*) FROM group_messages WHERE umo=? AND summarized=?", (umo, state)).fetchone()[0]
        rows = db.execute(f"SELECT * FROM group_messages WHERE umo=? AND summarized=? ORDER BY id {order} LIMIT ? OFFSET ?",
                          (umo, state, size, offset))
        return {"total": total, "items": [
            {**self._handle(room, section, row, row["content"]), "at": row["ts"],
             "nickname": scrub(row["nickname"], 48), "text": scrub(row["content"], 1500),
             "reason": scrub(row["hold_reason"], 24), "excluded": self.plugin.background.matches(row["content"])}
            for row in rows
        ]}

    def _experiences(self, db, memory, room, body):
        umo = room["umo"]
        size = _int(body, "size", 8, 1, 30)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        total = db.execute("SELECT COUNT(*) FROM group_experiences WHERE umo=?", (umo,)).fetchone()[0]
        items = []
        aliases = memory._room_aliases(db, umo)
        rows = db.execute("SELECT * FROM group_experiences WHERE umo=? ORDER BY id DESC LIMIT ? OFFSET ?",
                          (umo, size, offset))
        for row in rows:
            evidence = []
            for mid in json.loads(row["source_ids"]):
                m = db.execute("SELECT nickname,sender_id,authored,ts FROM group_messages "
                               "WHERE umo=? AND id=? AND summarized=1", (umo, mid)).fetchone()
                if m:
                    name = aliases.get(m["nickname"], {}).get(m["sender_id"], m["nickname"])
                    evidence.append({"nickname": scrub(name, 48), "text": scrub(m["authored"], 180), "at": m["ts"]})
            items.append({**self._handle(room, "experiences", row, row["note"]), "at": row["ts"],
                          "text": scrub(row["note"], 200), "evidence": evidence,
                          "excluded": memory.exclude(umo, row["note"])})
        return {"total": total, "items": items}

    def _change(self, db, memory, room, body):
        section, op = _text(body, "section", 20), _text(body, "op", 20)
        tables = {"digests": ("group_digests", "digest_text"), "experiences": ("group_experiences", "note"),
                  "held": ("group_messages", "content"), "backlog": ("group_messages", "content")}
        token = _text(body, "id", 40)
        if section not in tables or not re.fullmatch(r"\d{1,18}\.[0-9a-f]{16}", token):
            raise ValueError("无效请求")
        table, column = tables[section]
        args = (room["umo"], int(token.split(".")[0]))
        row = db.execute(f"SELECT * FROM {table} WHERE umo=? AND id=?", args).fetchone()
        if not row or not hmac.compare_digest(token, self._handle(room, section, row, row[column])["id"]):
            raise ValueError("内容有变化，请刷新后再试")
        if section == "backlog":
            if op != "hold" or row["summarized"] != 0:
                raise ValueError("消息已处理")
            if room["umo"] in getattr(getattr(self.plugin, "digests", None), "tasks", {}):
                raise ValueError("正在整理，请等这一轮完成后再操作")
            db.execute("UPDATE group_messages SET summarized=2, hold_reason='手动隔离' WHERE umo=? AND id=?", args)
        elif section == "held":
            if row["summarized"] != 2:
                raise ValueError("消息已处理")
            if op == "restore":
                if self.plugin.background.matches(row["content"]):
                    raise ValueError("这条仍在群记忆排除词范围内")
                db.execute("UPDATE group_messages SET summarized=0, hold_reason='' WHERE umo=? AND id=?", args)
            elif op == "delete":
                db.execute("DELETE FROM group_messages WHERE umo=? AND id=?", args)
            else:
                raise ValueError("操作无效")
        elif op in ("hide", "restore"):
            db.execute(f"UPDATE {table} SET hidden=? WHERE umo=? AND id=?", (op == "hide", *args))
        elif op == "delete":
            db.execute(f"DELETE FROM {table} WHERE umo=? AND id=?", args)
        else:
            raise ValueError("操作无效")
        return {}

    def _glossary(self, db, memory, room, body):
        umo, now = room["umo"], time.time()
        size = _int(body, "size", 50, 1, 100)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        where = " FROM group_glossary WHERE umo=? AND expires_at>?"
        total = db.execute("SELECT COUNT(*)" + where, (umo, now)).fetchone()[0]
        rows = db.execute(
            "SELECT term, meaning, hits, expires_at"
            + where
            + " ORDER BY hits DESC, expires_at DESC, term_key LIMIT ? OFFSET ?",
            (umo, now, size, offset),
        )
        return {
            "total": total,
            "items": [
                {
                    "term": scrub(r["term"], 20),
                    "meaning": scrub(r["meaning"], 40),
                    "hits": r["hits"],
                    "expires_at": r["expires_at"],
                    # A meaning heard once waits for a second witness before she uses it.
                    "used": r["hits"] >= 2,
                }
                for r in rows
            ],
        }

    # ───────── lore ─────────

    def lore(self, username, body):
        route = {
            "overview": None,
            "entries": self._entries,
            "entry": self._entry,
            "aliases": self._aliases,
            "probe": self._probe,
        }
        if body["action"] not in route:
            return {"ok": False, "error": "操作无效"}

        def work():
            library = self.plugin.lore_db
            if not library.db_path.exists():
                raise ValueError("卡丘设定库没读到，请重装插件包")
            if body["action"] == "overview":
                return self._overview()
            with library._connect() as db:
                return route[body["action"]](db, body)

        return self._guard(work)

    def _overview(self):
        """Totals of the read-only library. It only changes with the plugin package."""
        if self._library is None:
            library = self.plugin.lore_db
            stats = dict.fromkeys(("titles", "chunks", "aliases", "strong", "notes"), 0)
            categories = []
            if library.db_path.exists():
                with library._connect() as db:
                    rows = db.execute(
                        """SELECT category, COUNT(*) AS chunks, COUNT(DISTINCT title) AS titles
                           FROM lore_chunks GROUP BY category
                           ORDER BY chunks DESC, category"""
                    ).fetchall()
                    aliases, strong = db.execute(
                        "SELECT COUNT(*), COALESCE(SUM(strong!=0),0) FROM entity_aliases"
                    ).fetchone()
                categories = [
                    {"name": r["category"], "chunks": r["chunks"], "titles": r["titles"]}
                    for r in rows
                ]
                stats = {
                    "titles": sum(c["titles"] for c in categories),
                    "chunks": sum(c["chunks"] for c in categories),
                    "aliases": aliases,
                    "strong": strong,
                    "notes": sum(c["titles"] for c in categories if c["name"] == NOTES),
                }
            self._library = {"stats": stats, "categories": categories}
        return self._library

    @staticmethod
    def _entries(db, body):
        size = _int(body, "size", 30, 1, 50)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        category, query = _text(body, "category", 40), _text(body, "q", 60)
        # A name the group uses finds the entry too, not only its page title.
        where = """ FROM lore_chunks WHERE (?='' OR category=?) AND (
            instr(lower(title),lower(?)) OR title IN (
                SELECT target_title FROM entity_aliases WHERE ?!='' AND instr(lower(alias),lower(?))
            )) GROUP BY title, category"""
        args = (category, category, query, query, query)
        total = db.execute(
            "SELECT COUNT(*) FROM (SELECT 1" + where + ")", args
        ).fetchone()[0]
        rows = db.execute(
            "SELECT title, category, COUNT(*) AS chunks"
            + where
            + " ORDER BY chunks DESC, title LIMIT ? OFFSET ?",
            (*args, size, offset),
        )
        return {"total": total, "items": [dict(r) for r in rows]}

    def _entry(self, db, body):
        title, category = _text(body, "title", 120), _text(body, "category", 40)
        # A link from the alias table knows the title only. Notes come first, as in retrieval.
        found = db.execute(
            "SELECT category FROM lore_chunks WHERE title=? "
            "ORDER BY category!=?, priority, id LIMIT 1",
            (title, category),
        ).fetchone()
        if not found:
            raise ValueError("没有这个条目")
        category = found["category"]
        chunks = db.execute(
            "SELECT id, section, priority, content FROM lore_chunks "
            "WHERE title=? AND category=? ORDER BY id",
            (title, category),
        ).fetchall()
        aliases = db.execute(
            "SELECT alias, strong FROM entity_aliases WHERE target_title=? AND alias!=? "
            "ORDER BY strong DESC, alias",
            (title, title),
        )
        return {
            "title": title,
            "category": category,
            "total": len(chunks),
            "aliases": [{"alias": r["alias"], "strong": bool(r["strong"])} for r in aliases],
            "chunks": [
                {
                    "id": r["id"],
                    "section": r["section"],
                    "priority": r["priority"],
                    "chars": len(_body(r["content"])),
                    "text": _body(r["content"]),
                }
                for r in chunks
            ],
            "related": self._related(db, title, category),
        }

    @staticmethod
    def _related(db, title, category, limit=14):
        """Neighbours read off page titles and shared names. The library stores no links."""
        pages = db.execute(
            "SELECT title, category, COUNT(*) AS chunks FROM lore_chunks "
            "GROUP BY title, category ORDER BY chunks DESC, title"
        ).fetchall()
        titles = {p["title"] for p in pages}
        characters = {p["title"] for p in pages if p["category"] == "超弦体"}
        story = "剧情故事/"

        def owner(name):
            # 「剧情故事/星绘羁绊剧情《…》」belongs to the longest character name it starts with.
            rest = name[len(story) :]
            return max((c for c in characters if rest.startswith(c)), key=len, default="")

        stem = owner(title) if title.startswith(story) else title.split("/")[0]
        kin = {}
        if stem and stem != title and stem in titles:
            kin[stem] = "主条目"
        for page in pages:
            name = page["title"]
            if not stem or name in kin:
                continue
            if name.startswith(stem + "/"):
                kin[name] = "同名页面"
            elif name.startswith(story) and owner(name) == stem:
                kind = re.search(r"(羁绊|初识|生日)剧情", name)
                kin[name] = kind[0] if kind else "相关剧情"
        for row in db.execute(
            """SELECT DISTINCT b.target_title FROM entity_aliases AS a
               JOIN entity_aliases AS b ON b.alias=a.alias
               WHERE a.target_title=? AND b.target_title!=?""",
            (title, title),
        ):
            kin.setdefault(row[0], "同一个叫法")
        kin.pop(title, None)
        order = ["主条目", "同名页面", "羁绊剧情", "初识剧情", "生日剧情", "相关剧情", "同一个叫法"]
        related, seen = [], set()
        for page in sorted(
            (p for p in pages if p["title"] in kin),
            key=lambda p: order.index(kin[p["title"]]),
        ):
            # A title may live in two categories. Link the larger page once.
            if page["title"] in seen:
                continue
            seen.add(page["title"])
            related.append({**dict(page), "kin": kin[page["title"]]})
        return related[:limit]

    @staticmethod
    def _aliases(db, body):
        size = _int(body, "size", 50, 1, 100)
        offset = (_int(body, "page", 1, 1, 100000) - 1) * size
        query = _text(body, "q", 60)
        where = """ FROM entity_aliases WHERE
            instr(lower(alias),lower(?)) OR instr(lower(target_title),lower(?))"""
        total = db.execute("SELECT COUNT(*)" + where, (query, query)).fetchone()[0]
        rows = db.execute(
            "SELECT alias, target_title, strong"
            + where
            + " ORDER BY strong DESC, alias, target_title LIMIT ? OFFSET ?",
            (query, query, size, offset),
        )
        return {
            "total": total,
            "items": [
                {"alias": r["alias"], "target": r["target_title"], "strong": bool(r["strong"])}
                for r in rows
            ],
        }

    def _probe(self, db, body):
        """What one message would bring along, by the calls a real reply makes."""
        plugin, library = self.plugin, self.plugin.lore_db
        text = _text(body, "q", 500)
        if not text:
            raise ValueError("先写一句话")
        get = plugin.cfg.get
        titles, _ = library.detect_entities(text, "")
        ahead = bool(get("enable_lore_pre_inject", True))
        top = max(1, int(get("lore_top_k", 4)))
        budget = max(0, int(get("lore_inject_max_chars", 2000)))
        brought = library.entity_hits(titles, f"{text} ", top, max_chars=budget) if ahead else []
        seen = {chunk_id for chunk_id, _ in brought}
        found = library.search_hits(
            text, max_chars=max(0, int(get("lore_search_max_chars", 2200))), exclude=seen
        )

        ids = [chunk_id for chunk_id, _ in (*brought, *found)]
        where = {}
        if ids:
            marks = ",".join("?" for _ in ids)
            for r in db.execute(
                f"SELECT id, title, category, section FROM lore_chunks WHERE id IN ({marks})",
                ids,
            ):
                where[r["id"]] = r

        def shown(hits):
            return [
                {
                    "id": chunk_id,
                    "title": where[chunk_id]["title"],
                    "category": where[chunk_id]["category"],
                    "section": where[chunk_id]["section"],
                    "chars": len(_body(content)),
                    "text": _body(content),
                }
                for chunk_id, content in hits
                if chunk_id in where
            ]

        low = text.lower()
        names = []
        for title in titles:
            # Show the longest name in the message that points here, if a name did it.
            via, strong = "", True
            for table, kind in ((library.strong_aliases, True), (library.contextual_aliases, False)):
                for alias, targets in table.items():
                    if title in targets and alias.lower() in low and len(alias) > len(via):
                        via, strong = alias, kind
                if via:
                    break
            names.append({"alias": via, "target": title, "strong": strong})
        return {
            "names": names,
            "ahead": ahead,
            "hits": shown(brought),
            "limit": {"top": top, "chars": budget},
            "search": shown(found),
        }
