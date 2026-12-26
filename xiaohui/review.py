"""Opt-in group activity and human annotations. No model calls or chat commands."""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from .trace import tidy

# Keep text for a human to read. Do not retain links with signatures, attachments,
# raw provider bodies, tool results, credentials or model reasoning.
_SECRET = (
    r"(?i)(?:(?:api[_ -]?key|authorization|cookie|password|(?:access[_ -]?|refresh[_ -]?)?token|bearer|secret)|密码|口令|验证码|密钥)\s*[\"']?\s*[:：= ]\s*[^\r\n]+"
    r"|(?:https?://|file:///|base64://|data:(?:image|audio|video)/)\S+"
    r"|(?:sk-|AQ\.|AIza|gh[pousr]_|github_pat_|eyJ)[\w.+/=-]{6,}"
    r"|[\w.+-]+@[\w.-]+\.[a-z]{2,}"
)
_PRIVATE = re.compile(_SECRET + r"|\d{7,}|[A-Za-z0-9+/_=-]{48,}")
# Names the plugin or the dashboard gave: prompt versions and model ids. A run of digits
# there is a hash or a release date, not an account, and a slash only separates parts.
_PRIVATE_NAME = re.compile(_SECRET + r"|[A-Za-z0-9+_=-]{48,}")
_FIELDS = (
    "id,at,nickname,text,kind,reason,stage,mode,model,reply,caption,"
    "decision_score,reply_score,preferred,note,approved,revision"
)
_STATUS = {
    "pending": " AND reviewed=0",
    "reviewed": " AND reviewed=1",
    "approved": " AND approved=1",
    "all": "",
}


def scrub(value, limit=1600):
    if not isinstance(value, str):
        return ""
    return _PRIVATE.sub("[隐去]", value[: limit * 2].replace("\x00", "")).strip()[
        :limit
    ]


def scrub_name(value, limit=120):
    """Redact a model id or version label without mistaking its digits for an account."""
    if not isinstance(value, str):
        return ""
    return _PRIVATE_NAME.sub("[隐去]", value[: limit * 2].replace("\x00", "")).strip()[
        :limit
    ]


def _int(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("数字超出范围")
    return value


def _field(payload, key, limit):
    value = payload.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{key} 最多 {limit} 字")
    return scrub(value, limit)


def _row(row):
    value = dict(row)
    value["approved"] = bool(value["approved"])
    return value


def activity_page(db, key, body, *, split=False):
    """Filter before pagination. The caller has checked reviewer and room access."""
    size = _int(body.get("size", 20), 1, 100)
    page = _int(body.get("page", 1), 1, 100000)
    query = _field(body, "q", 100)
    status = body.get("status", "all")
    kind = body.get("kind", "all")
    kinds = ("near", "idle") if split else ("all", "chime", "direct", "followup", "silent")
    if not isinstance(status, str) or status not in _STATUS or kind not in kinds:
        raise ValueError("筛选项无效")
    where = " FROM activities WHERE room=?" + _STATUS[status]
    params = [key]
    if split:
        where += " AND kind='silent' AND stage" + ("!=?" if kind == "near" else "=?")
        params.append("旁听")
    elif kind != "all":
        where += " AND kind=?"
        params.append(kind)
    for column in ("model", "mode"):
        value = body.get(column)
        if value is None:
            continue
        if not isinstance(value, str) or len(value) > 120:
            raise ValueError("筛选项无效")
        where += f" AND {column}=?"
        params.append(value)
    if query:
        where += (
            " AND instr(lower(nickname||' '||text||' '||caption||' '||reply"
            "||' '||note||' '||preferred),lower(?))"
        )
        params.append(query)
    total = db.execute("SELECT COUNT(*)" + where, params).fetchone()[0]
    rows = db.execute(
        "SELECT " + _FIELDS + where + " ORDER BY at DESC,id DESC LIMIT ? OFFSET ?",
        (*params, size, (page - 1) * size),
    )
    return {"total": total, "items": [_row(row) for row in rows]}


class ReviewStore:
    """One activity per inbound event. Human changes use optimistic concurrency."""

    def __init__(self, folder: Path, cfg: dict, memory):
        self.path = folder / "xiaohui_review.sqlite3"
        self.memory = memory
        groups, users = cfg.get("review_groups", []), cfg.get("reviewers", [])
        if not isinstance(groups, list) or not isinstance(users, list):
            raise TypeError("请用列表填写群和审阅者")
        if any(not isinstance(s, str) or not s.strip() for s in users):
            raise ValueError("后台用户名无效")
        self.allowed = {
            str(s).strip() for s in groups if type(s) in (str, int) and str(s).strip()
        }
        self.reviewers = {s.strip() for s in users}
        self.days = min(90, max(1, int(cfg.get("review_retention_days", 14))))
        self.capacity = min(50000, max(100, int(cfg.get("review_max_events", 5000))))
        self.enabled = bool(cfg.get("enable_review") is True and self.allowed)
        if not self.enabled:
            return
        with self._db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rooms (
                    id TEXT PRIMARY KEY, umo TEXT NOT NULL UNIQUE, gid TEXT NOT NULL, label TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS activities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL,
                    at REAL NOT NULL, nickname TEXT NOT NULL, text TEXT NOT NULL,
                    kind TEXT NOT NULL, stage TEXT NOT NULL, reason TEXT NOT NULL,
                    mode TEXT NOT NULL, model TEXT NOT NULL, caption TEXT NOT NULL,
                    reply TEXT NOT NULL, detail TEXT NOT NULL,
                    decision_score INTEGER DEFAULT 0, reply_score INTEGER DEFAULT 0,
                    preferred TEXT DEFAULT '', note TEXT DEFAULT '', approved INTEGER DEFAULT 0,
                    reviewed INTEGER DEFAULT 0, revision INTEGER DEFAULT 0,
                    FOREIGN KEY(room) REFERENCES rooms(id)
                );
                CREATE INDEX IF NOT EXISTS ix_review_room ON activities(room, at DESC, id DESC);
                CREATE INDEX IF NOT EXISTS ix_review_time ON activities(at);
            """)
            self._expire(db)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=0.25)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def allows(self, umo, gid):
        return bool(
            self.enabled and gid and (gid in self.allowed or umo in self.allowed)
        )

    def permitted(self, username):
        # Both supported host versions attach the logged-in dashboard identity.
        return bool(
            self.enabled
            and isinstance(username, str)
            and username.strip()
            and not username.startswith("api_key:")
            and (not self.reviewers or username in self.reviewers)
        )

    def _expire(self, db):
        db.execute(
            "DELETE FROM activities WHERE at < ?", (time.time() - 86400 * self.days,)
        )

    def _room(self, db, umo, gid, label):
        room = db.execute("SELECT id FROM rooms WHERE umo=?", (umo,)).fetchone()
        if room:
            return room["id"]
        key = secrets.token_hex(12)
        title = scrub(label, 40) or "群聊"
        db.execute(
            "INSERT INTO rooms VALUES(?,?,?,?)", (key, umo, gid, f"{title} · {key[:5]}")
        )
        return key

    def capture(self, umo, gid, label, state):
        if not self.allows(umo, gid):
            return
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            room = self._room(db, umo, gid, label)
            details = {
                k: scrub(state.get(k), size)
                for k, size in (
                    ("quote", 600),
                    ("draft", 2200),
                    ("search", 120),
                    ("evidence", 2400),
                )
            }
            # Reference the selected record so deletion and expiry also remove its quote.
            if state.get("previous_id"):
                details["previous_id"] = state["previous_id"]
            if state.get("merged_id"):
                details["merged_id"] = state["merged_id"]
            details["vision_model"] = scrub_name(state.get("vision_model"))
            details["prompt_version"] = scrub_name(state.get("prompt_version"), 96)
            details["trace"] = tidy(state.get("trace"))
            details["decision"] = {
                k: scrub(v, 180) if isinstance(v, str) else v
                for k, v in state.get("decision", {}).items()
                if isinstance(v, (int, float, str, bool))
            }
            values = (
                scrub(state.get("nickname"), 48) or "群友",
                scrub(state.get("text"), 2000),
                state["kind"],
                state["stage"],
                state["reason"],
                state.get("mode", ""),
                scrub_name(state.get("model")),
                scrub(state.get("caption"), 1800),
                scrub(state.get("reply"), 6000),
                json.dumps(details, ensure_ascii=False),
            )
            if state.get("id"):
                # A late callback must never recreate a deleted sample or silently
                # change a previously approved training target's input.
                db.execute(
                    """UPDATE activities SET nickname=?,text=?,kind=?,stage=?,reason=?,
                              mode=?,model=?,caption=?,reply=?,detail=?,revision=revision+1,
                              approved=0 WHERE room=? AND id=?""",
                    (*values, room, state["id"]),
                )
                return
            self._expire(db)
            new_id = db.execute(
                """INSERT INTO activities(room,at,nickname,text,kind,stage,reason,
                                mode,model,caption,reply,detail) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (room, state["at"], *values),
            ).lastrowid
            db.execute(
                """DELETE FROM activities WHERE room=? AND (at,id) <=
                          (SELECT at,id FROM activities WHERE room=? ORDER BY at DESC,id DESC LIMIT 1 OFFSET ?)""",
                (room, room, self.capacity),
            )
        state["id"] = new_id

    def _profiles(self, umo, query, size, offset):
        if self.memory is None:
            return {"items": [], "total": 0}
        with self.memory._connect() as db:
            self.memory._refresh_profiles(db, umo, time.time())
            where = """ FROM member_profiles WHERE umo=? AND
                (instr(lower(nickname),lower(?)) OR instr(lower(notes),lower(?)))"""
            args = (umo, query, query)
            count = db.execute("SELECT COUNT(*)" + where, args).fetchone()[0]
            rows = db.execute(
                "SELECT nickname,notes,msg_count,updated_at"
                + where
                + " ORDER BY updated_at DESC,member_key LIMIT ? OFFSET ?",
                (*args, size, offset),
            )
            return {
                "total": count,
                "items": [
                    {
                        "nickname": scrub(r[0], 48),
                        "notes": scrub(r[1]),
                        "msg_count": r[2],
                        "updated_at": r[3],
                    }
                    for r in rows
                ],
            }

    def handle(self, username, body):
        if not self.permitted(username):
            return {"ok": False, "error": "当前账号未获审阅权限或功能未开启"}
        if type(body) is not dict or type(body.get("action")) is not str:
            return {"ok": False, "error": "无效请求"}
        try:
            with self._db() as db:
                if body["action"] in ("save", "delete"):
                    db.execute("BEGIN IMMEDIATE")
                self._expire(db)
                return {"ok": True, **self._route(db, body)}
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        except sqlite3.Error:
            return {"ok": False, "error": "审阅库暂时不可用，请稍后重试"}

    def _route(self, db, body):
        action = body["action"]
        if action == "groups":
            rows = db.execute("""SELECT r.*,COUNT(a.id) AS count,COUNT(a.id)-COALESCE(SUM(a.reviewed),0)
                AS pending FROM rooms r JOIN activities a ON a.room=r.id
                GROUP BY r.id ORDER BY MAX(a.at) DESC""")
            groups = [
                {k: r[k] for k in ("id", "label", "count", "pending")}
                for r in rows
                if self.allows(r["umo"], r["gid"])
            ]
            return {"groups": groups, "retention_days": self.days}
        key = body.get("group")
        if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{24}", key):
            raise ValueError("群聊不可用")
        room = db.execute("SELECT * FROM rooms WHERE id=?", (key,)).fetchone()
        if not room or not self.allows(room["umo"], room["gid"]):
            raise ValueError("群聊不可用")
        if action == "list":
            return activity_page(db, key, body)
        if action == "profiles":
            size = _int(body.get("size", 20), 1, 50)
            offset = (_int(body.get("page", 1), 1, 100000) - 1) * size
            query = _field(body, "q", 100)
            return self._profiles(room["umo"], query, size, offset)
        if action == "summary":
            # Separate unrated decisions from genuine one-star ratings.
            rows = db.execute(
                """SELECT kind, model, json_extract(detail,'$.prompt_version') AS variant,
                COUNT(*) AS n,COUNT(NULLIF(decision_score,0)) AS dn,
                ROUND(AVG(NULLIF(decision_score,0)),2) AS decision,
                COUNT(NULLIF(reply_score,0)) AS rn,ROUND(AVG(NULLIF(reply_score,0)),2) AS response,
                SUM(approved) AS approved FROM activities WHERE room=? AND reviewed=1
                GROUP BY kind,model,variant ORDER BY n DESC,MAX(at) DESC LIMIT 100""",
                (key,),
            )
            return {"items": [dict(r) for r in rows]}
        if action == "export":
            return self._export(db, key)
        pk = _int(body.get("id"), 1, 2**53 - 1)
        where = " WHERE room=? AND id=?"
        fetch = "SELECT " + _FIELDS + ",detail FROM activities" + where
        match = (key, pk)
        row = db.execute(fetch, match).fetchone()
        if not row:
            raise ValueError("记录不存在或已过期")
        if action == "detail":
            item = _row(row)
            item.update(json.loads(item.pop("detail")))
            merged_id = item.pop("merged_id", None)
            if merged_id:
                merged = db.execute(
                    "SELECT nickname,text,reply,stage FROM activities WHERE room=? AND id=?",
                    (key, merged_id),
                ).fetchone()
                if merged:
                    item["merged"] = dict(merged)
            previous_id = item.pop("previous_id", None)
            if previous_id:
                previous = db.execute(
                    "SELECT nickname,text,reply FROM activities WHERE room=? AND id=? AND reply!=''",
                    (key, previous_id),
                ).fetchone()
                if previous:
                    item["previous"] = dict(previous)
            cols = "SELECT id,at,nickname,text,reply FROM activities WHERE room=?"
            cursor = (key, row["at"], pk)
            before = db.execute(
                cols + " AND (at,id)<=(?,?) ORDER BY at DESC,id DESC LIMIT 7", cursor
            ).fetchall()
            after = db.execute(
                cols + " AND (at,id)>(?,?) ORDER BY at,id LIMIT 4", cursor
            ).fetchall()
            item["context"] = [
                {
                    "at": r["at"],
                    "nickname": r["nickname"],
                    "text": r["text"][:600],
                    "reply": r["reply"][:600],
                    "focus": r["id"] == pk,
                }
                for r in [*reversed(before), *after]
            ]
            return {"item": item}
        if action not in ("save", "delete"):
            raise ValueError("操作无效")
        revision = _int(body.get("revision"), 0, 2**53 - 1)
        if revision != row["revision"]:
            raise ValueError("记录已有变化，请刷新后重新审阅")
        if action == "delete":
            db.execute("DELETE FROM activities" + where, match)
            return {}
        ds = _int(body.get("decision_score", 0), 0, 5)
        rs = _int(body.get("reply_score", 0), 0, 5)
        preferred = _field(body, "preferred", 2400)
        note = _field(body, "note", 800)
        approved = body.get("approved", False)
        if type(approved) is not bool or (approved and not preferred):
            raise ValueError("导出前请填入期望回复，期望旁听可写 SKIP")
        reviewed = int(bool(ds or rs or note or preferred))
        db.execute(
            """UPDATE activities SET decision_score=?,reply_score=?,preferred=?,note=?,
                    approved=?,reviewed=?,revision=revision+1"""
            + where,
            (ds, rs, preferred, note, approved, reviewed, *match),
        )
        return self._route(db, {"action": "detail", "id": pk, "group": key})

    def _export(self, db, key):
        # Only reviewer-selected targets. No later turns, notes, account IDs,
        # member profiles, raw drafts or automatically inferred user feedback.
        rows = db.execute(
            """SELECT id,nickname,text,detail,caption,preferred,kind,
                           decision_score,reply_score FROM activities
                           WHERE room=? AND approved=1 AND preferred!='' ORDER BY id""",
            (key,),
        )
        lines = []
        length = 0
        for r in rows:
            detail = json.loads(r["detail"])

            def mask(text, nickname=r["nickname"]):
                return re.sub(
                    r"@[^\s，。！？、：:]{1,40}",
                    "@群友",
                    text.replace(nickname, "群友"),
                )

            content = "\n".join(
                mask(label + val)
                for label, val in (
                    ("引用：", detail["quote"]),
                    ("群友：", r["text"]),
                    ("图注：", r["caption"]),
                )
                if val
            )
            silent = r["preferred"].upper() == "SKIP"
            record = {
                "task": "decision" if silent else "dialogue",
                "kind": r["kind"],
                "prompt_version": detail["prompt_version"],
                "decision_score": r["decision_score"],
                "reply_score": r["reply_score"],
                "messages": [{"role": "user", "content": content}],
            }
            if silent:
                record["action"] = "pass"
            else:
                record["messages"].append(
                    {"role": "assistant", "content": mask(r["preferred"])}
                )
            line = json.dumps(record, ensure_ascii=False)
            length += len(line.encode("utf8")) + 1
            if length > 8_000_000:
                raise ValueError("导出超过 8 MB，请减少本次勾选的样例")
            lines.append(line + "\n")
        return {"jsonl": "".join(lines), "count": len(lines)}
