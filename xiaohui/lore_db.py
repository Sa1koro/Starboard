"""Offline Strinova (卡拉彼丘) lore database with entity/alias detection and CJK hybrid search."""

from __future__ import annotations

import re
import sqlite3
from collections import Counter
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from pathlib import Path

SELF_NAMES = {"星绘", "星理恵", "Celestia", "小绘", "小绘精灵"}
PLAYER_CATEGORY = "玩家用语"
PLAYER_PAGES = {"喵言喵语", "梗百科"}
ALIAS_NOISE = re.compile(
    r"说明|明天|明白|相信|信息|微信|命令|指令|下令|潮汐|蝴蝶结|蝴蝶效应|蝴蝶刀|睡一觉|一觉醒来"
    r"|哈基米(?=.{0,6}(?:额度|过期|续费|订阅|模型|api))"
)
AWAKENING_SHORT = re.compile(r"[一二三]觉(?!醒)")
PLAYER_FOLLOWUP = re.compile(
    r"(?:那么|那|还有|所以)?(.{2,8}?)(?:呢|是谁|指谁|是啥|是什么|什么意思|啥意思|是哪个角色)[啊呀吗？?~～]*"
)

SKILL_CUES = ("技能", "大招", "主动", "被动", "战术", "觉醒", "护甲", "传甲", "传送")
SKILL_KINDS = {
    "主动技能": ("主动",), "被动技能": ("被动",), "终极技能": ("大招", "终极"), "战术技能": ("战术",),
}
SKILL_NAME_RE = re.compile(rf"\*\*(?:{'|'.join(SKILL_KINDS)})·(.+?)\*\*")

SELF_LORE_CUES = (
    *SKILL_CUES, "观星", "天文观测", "天文台", "赛季剧情",
    "身世", "背景", "过去", "母亲", "朝露公馆", "星庇所", "星芒咖啡", "星空板",
    "武器", "北极星", "静风", "阵营", "欧泊", "乌尔比诺", "剪刀手",
    "崩溃症", "逆弦化", "意识修补", "轮回", "锚定", "引航者",
    "心夏", "奥黛丽", "白墨", "香奈美", "芙拉薇娅", "米雪儿",
    "生日", "年龄", "几岁", "身高", "体重", "声优", "配音", "住哪", "88区",
    "外号", "绰号", "别称",
    "剧情", "故事", "誓约", "羁绊", "设定", "你是谁", "自我介绍",
)

GAME_CONTEXT_CUES = (
    "卡拉彼丘", "卡丘", "超弦", "弦化", "逆弦化", "欧泊", "剪刀手", "乌尔比诺",
    "星庇所", "巴布洛", "崩溃症", "引航者", "爆破", "推车", "极限推进",
    "晶源", "大招", "技能", "觉醒", "专武", "副武器", "弦能", "护甲", "阵营",
)
ROLE_QUESTIONS = ("哪个角色", "什么角色", "啥角色")

STORY_CATEGORIES = (
    "赛季剧情", "角色剧情", "活动剧情", "剧情故事", "档案馆", "卡丘通讯", "誓约", "世界观设定",
)
STORY_CUES = (
    "剧情", "主线", "故事", "事件", "发生", "当时", "曾经", "后来", "去过", "来过",
    "初识", "羁绊", "相遇", "关系", "受伤", "观星", "天文观测", "天文台", "屋顶", "天台",
)
INPATIENT_CUES = (
    "住院", "住过院", "住了院", "入院", "出院", "收治", "病房", "病床", "养伤", "病人",
    "接受治疗", "治疗过", "医治",
)
CARE_TERMS = ("病人", "患者", "治疗", "医院", "病床", "病房", "收治", "救治", "疗养", "伤情")

CJK_TOKEN_RE = re.compile(r"\d+区|[\u4e00-\u9fff]{2,}|[A-Za-z0-9_.\-]+")
# A passage below this share of the best score usually has only a common word in common.
RELEVANT_SHARE = 0.4

NUMBER = r"([一二三四五六七八九十]|\d{1,2})"
SEASON_RE = re.compile(rf"第\s*{NUMBER}\s*赛?季|{NUMBER}\s*赛季|(?<![a-z])s\s*{NUMBER}", re.I)
EPISODE_RE = re.compile(rf"第\s*{NUMBER}\s*[集话]|(?<![a-z])ep\.?\s*{NUMBER}", re.I)


def _number(pattern: re.Pattern[str], text: str) -> int | None:
    match = pattern.search(text)
    if not match:
        return None
    value = next(group for group in match.groups() if group)
    return int(value) if value.isdecimal() else "零一二三四五六七八九十".index(value)


def _extract_search_terms(query: str, anchors: set[str] | None = None) -> list[str]:
    """Keep whole keywords before expanding prose. Don't count fragments of known names."""
    for name in sorted(anchors or (), key=len, reverse=True):
        query = query.replace(name, " ")
    tokens = CJK_TOKEN_RE.findall(query.lower())
    terms = dict.fromkeys(tokens)
    for token in tokens:
        if "\u4e00" <= token[0] <= "\u9fff" and len(token) > 3:
            for i in range(len(token) - 1):
                for width in (3, 2):
                    terms[token[i : i + width]] = None
                if len(terms) >= 40:
                    break
    return list(terms)[:40]


def _diverse_hits(
    scored: list[tuple[float, int, str, str]], limit: int, max_chars: int,
    exclude: Collection[int], share: float = RELEVANT_SHARE,
) -> list[tuple[int, str]]:
    """Give another source a chance without excluding adjacent passages on the same page.

    Passages already shown are left out, and so are weak matches and the same text under
    another page title.
    """
    counts: Counter[str] = Counter()
    ranked = []
    seen: set[str] = set()
    best = max((row[0] for row in scored), default=0)
    for score, neg_id, title, content in sorted(scored, reverse=True):
        body = content.partition("\n")[2] or content
        if body not in seen and (best <= 0 or score >= best * share):
            seen.add(body)
            ranked.append((score - 3 * counts[title], neg_id, content))
            counts[title] += 1
    hits: list[tuple[int, str]] = []
    used = 0
    for _, neg_id, content in sorted(ranked, reverse=True):
        if len(hits) >= limit:
            break
        # A shorter passage further down may still fit. The best one is always kept whole.
        if -neg_id in exclude or (max_chars and hits and used + len(content) > max_chars):
            continue
        hits.append((-neg_id, content))
        used += len(content)
    return hits


class StrinovaLoreDB:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.strong_aliases: dict[str, list[str]] = {}
        self.contextual_aliases: dict[str, list[str]] = {}
        self._characters: set[str] = set()
        self._player_notes: dict[str, str] = {}
        self._player_terms: set[str] = set()
        self._player_pages = PLAYER_PAGES.copy()
        self._passages: list[sqlite3.Row] = []
        self._seasons: dict[int, str] = {}
        self._episodes: dict[int, set[int]] = {}
        self._skill_names: set[str] = set()
        self.chunk_count = 0
        self._load_metadata()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        uri = self.db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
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
            for r in conn.execute("SELECT title, content FROM lore_chunks WHERE category=?", (PLAYER_CATEGORY,)):
                self._player_notes[r["title"]] = r["content"]
            self._player_pages.update(self._player_notes)
            for table in (self.strong_aliases, self.contextual_aliases):
                self._player_terms.update(
                    word for word, targets in table.items() if any(t in self._player_notes for t in targets)
                )
            # Also add all distinct character/worldview page titles >= 2 chars as strong aliases
            for r in conn.execute(
                "SELECT DISTINCT title, category FROM lore_chunks WHERE category IN ('超弦体', '地图', '主武器', '星绘诊疗笔记(主观记忆)')"
            ):
                t = r["title"].strip()
                if r["category"] == "超弦体":
                    self._characters.add(t)
                if len(t) >= 2 and "/" not in t and ("·" not in t or t in self._characters):
                    self.strong_aliases.setdefault(t, []).append(t)

            for r in conn.execute("SELECT content FROM lore_chunks WHERE section = '角色技能'"):
                self._skill_names.update(SKILL_NAME_RE.findall(r["content"]))

            # Cache just the narrative pages of the static library. SQLite's default
            # full-text tokenizer misses Chinese words inside unsegmented sentences.
            self._passages = conn.execute(
                "SELECT id, title, category, content FROM lore_chunks "
                f"WHERE category IN ({','.join('?' for _ in STORY_CATEGORIES)}) ORDER BY id",
                STORY_CATEGORIES,
            ).fetchall()
            # A chunk with a new heading can also finish the previous episode.
            current: dict[str, int] = {}
            for r in self._passages:
                if r["category"] != "赛季剧情":
                    continue
                title = r["title"]
                season = _number(SEASON_RE, title)
                if season is not None:
                    self._seasons[season] = title
                headings = [int(n) for n in re.findall(r"\*\*EP(\d+)", r["content"], re.I)]
                self._episodes[r["id"]] = set(headings)
                if title in current:
                    self._episodes[r["id"]].add(current[title])
                if headings:
                    current[title] = headings[-1]

    def detect_entities(
        self, text: str, quoted_text: str = "", *, previous: str = ""
    ) -> tuple[list[str], bool]:
        """Detect referenced Strinova canonical titles and whether Lore Mode should activate.

        Returns:
            (matched_titles, should_enter_lore_mode)
        """
        titles = self._titles(f"{text}\n{quoted_text}".strip())
        if not titles and previous:
            titles = self.player_followup(text, previous)
        return titles, bool(titles)

    def player_followup(self, text: str, previous: str) -> list[str]:
        """Resolve a short second question against just the selected exchange."""
        follow = PLAYER_FOLLOWUP.fullmatch(text.strip())
        if not follow:
            return []
        word = follow[1]
        targets = self.contextual_aliases.get(word) or self.strong_aliases.get(word, [])
        if not self._player_pages.intersection(targets):
            return []
        prior = self._titles(previous)
        if not prior:
            return []
        # "那三觉呢" can inherit a single character. "那鲨鱼呢" introduces its own.
        actors = self._characters.intersection(prior)
        if AWAKENING_SHORT.fullmatch(word) and len(actors) == 1:
            return [*targets, *actors]
        return list(targets)

    def player_hint(self, text: str) -> str:
        """Give a passing group comment only the lines explaining words in this conversation."""
        titles = self._titles(text)
        notes = [self._player_notes[t] for t in titles if t in self._player_notes]
        if not notes:
            return ""
        clean = ALIAS_NOISE.sub(" ", text.lower())
        words = [word for word in self._player_terms if word in clean]
        lines = [
            line for note in notes for line in note.splitlines()[1:]
            if any(word in line for word in words)
        ]
        if not lines:
            return ""
        return "【卡丘玩家用语，按语境理解，保持星绘口吻】\n" + "\n".join(lines[:2])

    def _titles(self, text: str, *, tool: bool = False) -> list[str]:
        if not text or not self.db_path.exists():
            return []
        remaining = text.lower()
        # The middle of 一觉醒来 is also the name of the game's awakening mechanic.
        cues = ALIAS_NOISE.sub(" ", remaining)
        game = tool or any(cue in cues for cue in GAME_CONTEXT_CUES)
        season = _number(SEASON_RE, remaining)
        short_awake = AWAKENING_SHORT.search(cues)
        self_cue = game or short_awake or (season is not None and "季" in text) or any(
            cue in cues for cue in SELF_LORE_CUES
        )
        matched: list[str] = []
        # Consume longer names first: a substring may name a different character.
        for alias in sorted(self.strong_aliases, key=len, reverse=True):
            key = alias.lower()
            if key not in remaining or (alias in SELF_NAMES and not self_cue):
                continue
            if key.isascii() and not re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", remaining):
                continue
            remaining = remaining.replace(key, " ")
            matched.extend(self.strong_aliases[alias])
            game |= alias not in SELF_NAMES or alias == "星绘"

        if game or short_awake or any(cue in cues for cue in ROLE_QUESTIONS):
            remaining = ALIAS_NOISE.sub(" ", remaining)
            for alias, targets in self.contextual_aliases.items():
                if alias in remaining and (game or self._characters.intersection(targets)):
                    matched.extend(targets)
        if not matched and season in self._seasons and (
            game or "赛季剧情" in text or EPISODE_RE.search(text)
        ):
            matched.append(self._seasons[season])
        titles = list(dict.fromkeys(matched))
        if len(titles) > 6:
            # Don't let several related notes crowd out another named character.
            titles.sort(key=lambda t: (
                t not in self._player_pages and t not in self._characters, t not in text,
            ))
        return titles[:6]

    def retrieve_for_entities(
        self, titles: list[str], query_hint: str = "", limit: int = 4
    ) -> list[str]:
        """Rank entity pages, widening to passages only for story questions."""
        return [content for _, content in self.entity_hits(titles, query_hint, limit)]

    def search(self, query: str, limit: int = 5) -> list[str]:
        """Use the same ranking for the tool, without injecting a synthetic game title."""
        return [content for _, content in self.search_hits(query, limit)]

    def entity_hits(
        self, titles: list[str], query_hint: str = "", limit: int = 4, *, max_chars: int = 0
    ) -> list[tuple[int, str]]:
        """Like retrieve_for_entities, with chunk ids and a character budget (0 = no budget)."""
        return self._rank(titles, query_hint, limit, max_chars) if titles else []

    def search_hits(
        self, query: str, limit: int = 5, *, max_chars: int = 0, exclude: Collection[int] = ()
    ) -> list[tuple[int, str]]:
        """Like search, with chunk ids, a character budget and ids the model has already seen."""
        if not query or not query.strip():
            return []
        titles = self._titles(query, tool=True)
        return self._rank(titles, query.strip(), limit, max_chars, exclude, tool=True)

    def _rank(
        self, titles: list[str], query: str, limit: int, max_chars: int,
        exclude: Collection[int] = (), *, tool: bool = False,
    ) -> list[tuple[int, str]]:
        if limit <= 0 or not self.db_path.exists():
            return []
        season = _number(SEASON_RE, query)
        episode = _number(EPISODE_RE, query)
        named = [name for name in self._skill_names if name in query]
        inpatient = any(cue in query for cue in INPATIENT_CUES)
        actors = {t.split("·")[0] for t in titles if t in self._characters}
        player = self._player_pages.intersection(titles)
        topics = {t for t in titles if t not in self._characters and t not in player and t in query}
        explicit = season is not None or episode is not None
        combined_topics = bool(topics) and len((actors - SELF_NAMES) | topics) > 1
        # Two names for one player character ("唐猫和糖猫什么关系") don't imply a story.
        story_query = query.replace("关系", "") if player and len(actors) <= 1 else query
        event = inpatient or combined_topics or any(cue in story_query for cue in STORY_CUES)
        skill_query = ALIAS_NOISE.sub(" ", query)
        short_awake = bool(actors and AWAKENING_SHORT.search(skill_query))
        skill = short_awake or any(cue in skill_query for cue in SKILL_CUES) or (bool(named) and not event)
        if (event or explicit) and not (skill and actors):
            scored = self._story_scores(query, actors | topics, season, episode, inpatient)
            if scored or explicit:
                # Whoever names an episode wants all of it, not just the best passage.
                share = 0 if explicit else RELEVANT_SHARE
                return _diverse_hits(scored, limit, max_chars, exclude, share)

        # "卡丘" establishes context for a nickname. Its generic worldview pages add no definition.
        if player:
            titles = [t for t in titles if t in player or t in self._characters or t in topics]
        terms = _extract_search_terms(query, actors if skill else None)
        if not (titles or terms):
            return []

        # Plain pre-injection stays on idx_lore_title. Only explicit tool searches
        # need arbitrary substring matches. Rank before limiting in every path.
        params = list(titles)
        where = f"title IN ({','.join('?' for _ in params)})" if params else "0"
        if tool and terms and not player and not (skill and actors):
            where += " OR " + " OR ".join(
                "(title LIKE ? OR section LIKE ? OR content LIKE ?)" for _ in terms
            )
            for term in terms:
                params.extend([f"%{term}%"] * 3)

        title_order = {t: i for i, t in enumerate(titles)}
        kinds = [k for k, cues in SKILL_KINDS.items() if any(cue in query for cue in cues)]
        headings = [f"**{kind}·" for kind in kinds] + [f"·{name}**" for name in named]
        awakening = short_awake or "觉醒" in skill_query
        scored = []
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT id, title, category, section, priority, content FROM lore_chunks WHERE {where}",
                params,
            )
            for row in rows:
                title, section, content = row["title"], row["section"], row["content"]
                text = content.lower()
                score = 10 - row["priority"] * 3 - title_order.get(title, 16) * 0.5
                if row["category"] == PLAYER_CATEGORY:
                    if title not in player:
                        continue
                    score += 6 if skill and actors else 13
                elif title == "梗百科" and title in player and section == "编辑编写":
                    score += 9
                elif title == "喵言喵语" and title in player:
                    if section in ("概览", "注释"):
                        continue
                    score += 6
                    body = content.partition("\n")[2]
                    if section == "说明" or any(term in body for term in terms if len(term) >= 3):
                        score += 5
                    if section == "对局中":
                        score += 2
                elif section in ("核心认知", "概览", "角色"):
                    score += 2.5
                if section == "角色技能":
                    score += 9 * skill + 3 * sum(heading in content for heading in headings)
                    if skill and not (headings or awakening) and "**" not in content:
                        score += 3  # The overview names every skill in a few lines.
                elif awakening and "觉醒1·" in content:
                    score += 16 if short_awake else 11
                for term in terms:
                    if term in section.lower():
                        score += 4
                    elif term in text:
                        score += 1.2
                    if term == title.lower():
                        score += 3
                scored.append((score, -row["id"], title, content))
        return _diverse_hits(scored, limit, max_chars, exclude)

    def _story_scores(
        self, query: str, anchors: set[str], season: int | None, episode: int | None,
        inpatient: bool,
    ) -> list[tuple[float, int, str, str]]:
        query = EPISODE_RE.sub(" ", SEASON_RE.sub(" ", query))
        if inpatient:
            # Resolve conversational place references only in a care context.
            query = re.sub(r"你们?(?:家|那[里儿边]?|这[里儿边])", " 星庇所 ", query)
        # Common question fragments otherwise swamp rarer names in dialogue.
        query = re.sub(r"为?什么|怎么|发生|有没有|是不是|[了过]吗|剧情|故事", " ", query)
        sky = any(w in query for w in ("观星", "天文观测", "看星星", "望远镜"))
        if sky:
            query = query.replace("楼顶", "屋顶")
        terms = _extract_search_terms(query, anchors)
        scored = []
        for row in self._passages:
            if season is not None and row["title"] != self._seasons.get(season):
                continue
            if episode is not None and episode not in self._episodes.get(row["id"], ()):
                continue
            content = row["content"]
            coverage = sum(name in content for name in anchors)
            if anchors and not coverage:
                continue
            text = content.lower()
            score = 5 * coverage + sum(min(len(term), 4) for term in terms if term in text)
            if sky:
                # Place names often outnumber the sparse dialogue about an activity.
                score += 6 * sum(w in text for w in ("观星", "天文观测", "看星星", "屋顶"))
            if inpatient:
                score += 3 * sum(word in text for word in CARE_TERMS)
            if score or season or episode:
                if row["category"] == "赛季剧情":
                    score += 2
                elif not inpatient and any(
                    row["title"].startswith(name) or f"/{name}" in row["title"] for name in anchors
                ):
                    score += 3
                scored.append((score, -row["id"], row["title"], content))
        return scored
