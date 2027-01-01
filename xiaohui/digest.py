"""One resumable summary queue per group. Only explicit content refusals split a batch."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections import Counter
from dataclasses import dataclass

from astrbot.api import logger

from .compat import session_allows
from .memory import DIGEST_SYSTEM_PROMPT
from .observatory import PLUGIN
from .prompt import visible_text
from .trace import blame, cost


@dataclass(frozen=True)
class Room:
    """Only retain the authorization scope, never a complete chat event while waiting."""

    unified_msg_origin: str
    gid: str
    plugins_name: tuple | None = None

    def get_group_id(self):
        return self.gid

    def is_stopped(self):
        return False


class DigestError(Exception):
    """Fixed reason safe for display in the panel."""


def parse_digest(text):
    raw = visible_text(text or "")
    if not raw:
        raise DigestError("空回复")
    try:
        data, _ = json.JSONDecoder().raw_decode(raw[raw.index("{"):])
    except ValueError as exc:
        raise DigestError("格式错误") from exc
    topic = data.get("topic_digest")
    if not isinstance(topic, str) or not topic.strip():
        raise DigestError("缺少摘要")
    for key in ("member_notes", "experiences", "glossary"):
        items = data.get(key)
        data[key] = [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []
    return data


class DigestQueue:
    def __init__(self, context, memory, cfg, metrics, guard):
        self.context = context
        self.memory = memory
        self.cfg = cfg
        self.metrics = metrics
        self.guard = guard
        self.tasks = {}
        self.timers = {}
        self.startup = {}
        self.failures = Counter()
        self.slots = asyncio.Semaphore(2)
        self.closed = False
        with memory._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS digest_jobs(
                umo TEXT PRIMARY KEY, target INTEGER DEFAULT 0, failures INTEGER DEFAULT 0,
                retry_at REAL DEFAULT 0, last_error TEXT DEFAULT '', error_at REAL DEFAULT 0
            )""")
            for row in db.execute("SELECT umo, failures FROM digest_jobs WHERE failures>0"):
                self.failures[row["umo"]] = row["failures"]
            held = db.execute("SELECT DISTINCT umo FROM group_messages WHERE summarized=2").fetchall()
        for row in held:
            self.guard.refresh(memory, row[0])

    @property
    def size(self):
        return min(500, max(15, int(self.cfg.get("digest_batch_size", 40))))

    def status(self, db, umo):
        initial, last = self.startup.get(umo, (0, 0))
        state = db.execute(
            "SELECT failures, retry_at, last_error, error_at FROM digest_jobs WHERE umo=?", (umo,)
        ).fetchone()
        numbers = db.execute("""
            SELECT COUNT(*) AS pending, MIN(ts) AS oldest,
              COUNT(CASE WHEN id<=? THEN 1 END) AS startup_remaining,
              (SELECT COUNT(*) FROM group_messages WHERE umo=? AND summarized=2) AS held,
              (SELECT MAX(created_at) FROM group_digests WHERE umo=?) AS last_success
            FROM group_messages WHERE umo=? AND summarized=0
        """, (last, umo, umo, umo)).fetchone()
        return {**dict(state or {}), **dict(numbers), "batch": self.size, "startup_pending": initial}

    async def resume(self, store):
        """Recover known, authorized rooms even before the next chat event."""
        try:
            with store._db() as db:
                rooms = db.execute("SELECT umo, gid FROM rooms").fetchall()
        except sqlite3.Error:
            logger.warning("[XiaohuiCore] Could not read rooms for digest recovery")
            return
        for umo, gid in rooms:
            if not store.allows(umo, gid) or umo in self.startup:
                continue
            room = Room(umo, gid)
            if not await self.allowed(room):
                continue
            try:
                with self.memory._connect() as db:
                    count, last, legacy = db.execute(
                        "SELECT COUNT(*), MAX(id), COUNT(*) - COUNT(authored) "
                        "FROM group_messages WHERE umo=? AND summarized=0", (umo,)
                    ).fetchone()
                    # Only pre-upgrade messages lack authored text. Flush that tail once,
                    # preserving any saved target and retry deadline on later restarts.
                    if legacy:
                        db.execute("INSERT OR IGNORE INTO digest_jobs(umo, target) VALUES(?,?)", (umo, last))
                    job = db.execute("SELECT target FROM digest_jobs WHERE umo=?", (umo,)).fetchone()
            except sqlite3.Error:
                logger.warning("[XiaohuiCore] Could not read pending digest job")
                continue
            self.startup[umo] = (count, last or 0)
            self.metrics.group(umo)
            if count >= self.size or (job and job[0]):
                self.start(room)

    def observed(self, event, count):
        if self.closed or not count or event.is_stopped():
            return
        umo = event.unified_msg_origin
        if umo in self.tasks or umo in self.timers:
            return
        if count < self.size and not self.failures[umo]:
            with self.memory._connect() as db:
                if not db.execute("SELECT 1 FROM digest_jobs WHERE umo=? AND target>0", (umo,)).fetchone():
                    return
        selected = getattr(event, "plugins_name", None)
        self.start(Room(umo, str(event.get_group_id()), tuple(selected) if selected is not None else None))

    async def allowed(self, room):
        return (not self.closed and self.cfg.get("enable_group_memory", True)
                and await session_allows(self.context, room, PLUGIN))

    def start(self, room, *, manual=False):
        umo = room.unified_msg_origin
        if self.closed or umo in self.tasks:
            return False
        timer = self.timers.pop(umo, None)
        if timer:
            timer.cancel()
        self.tasks[umo] = asyncio.create_task(self.run(room, self.size, manual=manual))
        return True

    def _later(self, room, seconds):
        if not self.closed:
            self.timers[room.unified_msg_origin] = asyncio.get_running_loop().call_later(
                max(0.2, seconds), self.start, room
            )

    async def close(self):
        self.closed = True
        for timer in self.timers.values():
            timer.cancel()
        self.timers.clear()
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self.tasks.clear()

    def _fail(self, room, reason):
        umo = room.unified_msg_origin
        self.failures[umo] += 1
        delay = min(900, 45 * 2 ** min(5, self.failures[umo] - 1))
        now = time.time()
        self._later(room, delay)
        self.metrics.record(umo, "digest_failed", reason)
        logger.warning(f"[XiaohuiCore] Digest paused ({reason}), retry in {delay}s")
        try:
            with self.memory._connect() as db:
                db.execute("""INSERT INTO digest_jobs(umo, failures, retry_at, last_error, error_at)
                    VALUES(?,?,?,?,?) ON CONFLICT(umo) DO UPDATE SET failures=excluded.failures,
                    retry_at=excluded.retry_at, last_error=excluded.last_error, error_at=excluded.error_at""",
                    (umo, self.failures[umo], now + delay, reason, now))
        except sqlite3.Error:
            logger.warning("[XiaohuiCore] Digest state unavailable")

    async def run(self, room, size, *, manual=False):
        umo = room.unified_msg_origin
        current = asyncio.current_task()
        if self.tasks.get(umo, current) is not current:
            return
        self.tasks[umo] = current
        try:
            if not await self.allowed(room):
                return
            with self.memory._connect() as db:
                db.execute("INSERT OR IGNORE INTO digest_jobs(umo) VALUES(?)", (umo,))
                target, retry = db.execute("SELECT target,retry_at FROM digest_jobs WHERE umo=?", (umo,)).fetchone()
                if retry > time.time() and not manual:
                    self._later(room, retry - time.time())
                    return
                total, last = db.execute(
                    "SELECT COUNT(*), MAX(id) FROM group_messages WHERE umo=? AND summarized=0", (umo,)
                ).fetchone()
                # A partial split or failed manual run must finish even below the normal threshold.
                if total and (manual or total >= size):
                    target = last
                    db.execute("UPDATE digest_jobs SET target=? WHERE umo=?", (target, umo))
            if target and total:
                pid = str(self.cfg.get("summary_provider_id") or "").strip()
                if not pid:
                    pid = await self.context.get_current_chat_provider_id(umo=umo)
                if not pid:
                    raise DigestError("找不到模型")
                if not await self._drain(room, pid, size, target):
                    return
            self.failures.pop(umo, None)
            with self.memory._connect() as db:
                db.execute("UPDATE digest_jobs SET target=0, failures=0, retry_at=0 WHERE umo=?", (umo,))
                remaining = db.execute(
                    "SELECT COUNT(*) FROM group_messages WHERE umo=? AND summarized=0", (umo,)
                ).fetchone()[0]
            if remaining >= size:
                self._later(room, 1)
        except DigestError as exc:
            self._fail(room, str(exc))
        except sqlite3.Error:
            self._fail(room, "读写失败")
        except Exception as exc:
            self._fail(room, blame(exc) or "请求未完成")
        finally:
            self.tasks.pop(umo, None)

    async def _drain(self, room, pid, size, target):
        umo = room.unified_msg_origin
        pending = []
        calls = 0
        while True:
            if not pending:
                batch = [m for m in self.memory.fetch_unsummarized_batch(umo, limit=size) if m["id"] <= target]
                if not batch:
                    return True
                blocked = [m for m in batch if self.guard.matches(m["content"])]
                if blocked:
                    if not await self.allowed(room):
                        return False
                    self._hold(umo, blocked, "群记忆排除词")
                    batch = [m for m in batch if m not in blocked]
                    if not batch:
                        await asyncio.sleep(0)
                        continue
                pending.append(batch)
            if calls >= 16:
                # Yield to other rooms during large backfills or bursts of blocked messages.
                await asyncio.sleep(5)
                calls = 0
            batch = pending.pop()
            async with self.slots:
                if not await self.allowed(room):
                    return False
                calls += 1
                try:
                    response = await asyncio.wait_for(self.context.llm_generate(
                        chat_provider_id=pid, prompt=self.memory.digest_prompt(umo, batch),
                        system_prompt=DIGEST_SYSTEM_PROMPT, contexts=[], request_max_retries=1,
                    ), timeout=60)
                    if getattr(response, "role", "") == "err":
                        raise RuntimeError(response.completion_text)
                except Exception as exc:
                    reason = "超时" if isinstance(exc, TimeoutError) else blame(exc)
                    self.metrics.usage(umo, "摘要", 0, reason or "请求未完成")
                    if reason not in ("输入拦截", "输出拦截"):
                        raise DigestError(reason or "请求未完成") from exc
                    if len(batch) == 1:
                        if not await self.allowed(room):
                            return False
                        self._hold(umo, batch, reason)
                    else:
                        half = len(batch) // 2
                        pending.extend((batch[half:], batch[:half]))
                    continue
            self.metrics.usage(umo, "摘要", cost(response))
            data = parse_digest(response.completion_text)
            if not await self.allowed(room):
                return False
            try:
                self.memory.commit_digest(
                    umo=umo, max_msg_id=batch[-1]["id"], msg_count=len(batch),
                    message_ids=[m["id"] for m in batch], digest_text=data["topic_digest"],
                    member_notes=data["member_notes"], experiences=data["experiences"],
                    glossary=data["glossary"] if self.cfg.get("learn_glossary", True) else [],
                )
            except ValueError as exc:
                raise DigestError("批次已变化") from exc
            self.metrics.record(umo, "digest_ok")

    def _hold(self, umo, rows, reason):
        with self.memory._connect() as db:
            db.executemany(
                "UPDATE group_messages SET summarized=2, hold_reason=? "
                "WHERE umo=? AND id=? AND summarized=0",
                [(reason, umo, m["id"]) for m in rows],
            )
        self.guard.refresh(self.memory, umo)
        self.metrics.record(umo, "digest_held", reason)
