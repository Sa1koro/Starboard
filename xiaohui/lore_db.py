"""Offline Strinova (卡拉彼丘) lore database with entity/alias detection and CJK hybrid search."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SELF_NAMES = {"星绘", "星理恵", "Celestia", "小绘", "小绘精灵"}

SELF_LORE_CUES = (
    "身世", "背景", "过去", "母亲", "朝露公馆", "星庇所", "星芒咖啡", "星空板",
    "技能", "大招", "主动", "被动", "战术", "觉醒", "护甲", "传甲", "传送",
    "武器", "北极星", "静风", "阵营", "欧泊", "乌尔比诺", "剪刀手",
    "崩溃症", "逆弦化", "意识修补", "轮回", "锚定", "引航者",
    "心夏", "奥黛丽", "白墨", "香奈美", "芙拉薇娅", "米雪儿",
    "生日", "年龄", "几岁", "身高", "体重", "声优", "配音", "住哪", "88区",
    "剧情", "故事", "誓约", "羁绊", "设定", "你是谁", "自我介绍",
)

GAME_CONTEXT_CUES = (
    "卡拉彼丘", "卡丘", "超弦", "弦化", "逆弦化", "欧泊", "剪刀手", "乌尔比诺",
    "星庇所", "巴布洛", "崩溃症", "引航者", "爆破", "推车", "极限推进",
    "晶源", "大招", "技能", "觉醒", "专武", "副武器", "弦能", "护甲", "阵营",
)

CJK_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,}|[A-Za-z0-9_.\-]+")


def _extract_search_terms(query: str) -> list[str]:
    """Extract meaningful search terms & CJK bigrams/trigrams for robust Chinese matching."""
    terms: list[str] = []
    for tok in CJK_TOKEN_RE.findall(query):
        if tok not in terms:
            terms.append(tok)
        if "\u4e00" <= tok[0] <= "\u9fff" and len(tok) > 3:
            for width in (3, 2):
                for i in range(len(tok) - width + 1):
                    sub = tok[i : i + width]
                    if sub not in terms:
                        terms.append(sub)
    return terms[:24]


class StrinovaLoreDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.strong_aliases: dict[str, list[str]] = {}
        self.contextual_aliases: dict[str, list[str]] = {}
        self.chunk_count = 0
        self._load_metadata()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _load_metadata(self) -> None:
        if not self.db_path.exists():
            return
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM lore_chunks").fetchone()
            self.chunk_count = int(row["c"]) if row else 0
            for r in conn.execute("SELECT alias, target_title, strong FROM entity_aliases"):
                bucket = self.strong_aliases if r["strong"] else self.contextual_aliases
                bucket.setdefault(r["alias"], []).append(r["target_title"])
            # Also add all distinct character/worldview page titles >= 2 chars as strong aliases
            for r in conn.execute(
                "SELECT DISTINCT title, category FROM lore_chunks WHERE category IN ('超弦体', '地图', '主武器', '星绘诊疗笔记(主观记忆)')"
            ):
                t = r["title"].strip()
                if len(t) >= 2 and "/" not in t and "·" not in t:
                    self.strong_aliases.setdefault(t, []).append(t)

    def detect_entities(self, text: str, quoted_text: str = "") -> tuple[list[str], bool]:
        """Detect referenced Strinova canonical titles and whether Lore Mode should activate.

        Returns:
            (matched_titles, should_enter_lore_mode)
        """
        combined = f"{text}\n{quoted_text}".strip()
        if not combined or not self.db_path.exists():
            return [], False

        lower_combined = combined.lower()
        has_game_cue = any(cue.lower() in lower_combined for cue in GAME_CONTEXT_CUES)
        has_self_lore_cue = any(cue.lower() in lower_combined for cue in SELF_LORE_CUES)

        matched_titles: list[str] = []
        non_self_hit = False

        for alias, targets in self.strong_aliases.items():
            if alias.lower() in lower_combined:
                if alias in SELF_NAMES and not (has_self_lore_cue or has_game_cue):
                    # Just calling the bot's name in casual/technical chat
                    continue
                if alias not in SELF_NAMES:
                    non_self_hit = True
                for t in targets:
                    if t not in matched_titles:
                        matched_titles.append(t)

        if has_game_cue or non_self_hit:
            for alias, targets in self.contextual_aliases.items():
                if alias in combined:
                    non_self_hit = True
                    for t in targets:
                        if t not in matched_titles:
                            matched_titles.append(t)

        should_lore = bool(matched_titles) and (non_self_hit or has_self_lore_cue or has_game_cue)
        return matched_titles[:6], should_lore

    def retrieve_for_entities(
        self, titles: list[str], query_hint: str = "", limit: int = 4
    ) -> list[str]:
        """Retrieve the highest-value lore chunks for detected entities, ranked by query_hint."""
        if not titles or not self.db_path.exists():
            return []
        placeholders = ",".join("?" for _ in titles)
        hint_terms = _extract_search_terms(query_hint)

        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT id, title, category, section, priority, content FROM lore_chunks "
                f"WHERE title IN ({placeholders}) ORDER BY priority ASC, id ASC",
                tuple(titles),
            ).fetchall()

        scored: list[tuple[float, int, str]] = []
        title_order = {t: idx for idx, t in enumerate(titles)}
        for r in rows:
            base = (10 - r["priority"] * 3) - title_order.get(r["title"], 5) * 0.5
            sec = r["section"]
            content = r["content"]
            if sec in ("核心认知", "概览", "角色"):
                base += 2.5
            for term in hint_terms:
                if len(term) >= 2:
                    if term in sec:
                        base += 4.0
                    elif term in content:
                        base += 1.2
            scored.append((base, -r["id"], content))

        scored.sort(reverse=True)
        # Keep diversity across titles when multiple entities are queried
        selected: list[str] = []
        seen_ids: set[int] = set()
        for _, neg_id, content in scored:
            if len(selected) >= limit:
                break
            if neg_id not in seen_ids:
                seen_ids.add(neg_id)
                selected.append(content)
        return selected

    def search(self, query: str, limit: int = 5) -> list[str]:
        """Hybrid entity + CJK term search for the `search_strinova_wiki` LLM tool."""
        if not query or not query.strip() or not self.db_path.exists():
            return []
        q = query.strip()
        titles, _ = self.detect_entities(q, "卡拉彼丘")
        results = self.retrieve_for_entities(titles, query_hint=q, limit=max(2, limit // 2)) if titles else []
        seen = set(results)

        terms = _extract_search_terms(q)
        if not terms:
            return results[:limit]

        with self._connect() as conn:
            # Fetch candidate rows matching any primary term
            primary = [t for t in terms if len(t) >= 2][:8] or terms[:3]
            where_sql = " OR ".join("(title LIKE ? OR section LIKE ? OR content LIKE ?)" for _ in primary)
            params: list[str] = []
            for t in primary:
                pat = f"%{t}%"
                params.extend((pat, pat, pat))
            rows = conn.execute(
                f"SELECT id, title, category, section, priority, content FROM lore_chunks WHERE {where_sql} LIMIT 300",
                tuple(params),
            ).fetchall()

        scored: list[tuple[float, str]] = []
        for r in rows:
            c = r["content"]
            if c in seen:
                continue
            score = (3 - r["priority"]) * 2.0
            t_low = r["title"].lower()
            s_low = r["section"].lower()
            c_low = c.lower()
            for term in terms:
                tl = term.lower()
                w = min(4.0, len(tl) * 1.1)
                if tl == t_low:
                    score += w * 4.0
                elif tl in t_low:
                    score += w * 2.5
                if tl in s_low:
                    score += w * 1.8
                if tl in c_low:
                    score += w * 0.8
            scored.append((score, c))

        scored.sort(key=lambda x: x[0], reverse=True)
        for _, c in scored:
            if len(results) >= limit:
                break
            results.append(c)
            seen.add(c)
        return results[:limit]
