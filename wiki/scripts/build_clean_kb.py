#!/usr/bin/env python3
"""Build local Markdown bundles and the SQLite knowledge base from a Wiki snapshot."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

WIKI_ROOT = Path(__file__).resolve().parents[1]
KLBQ_DIR = WIKI_ROOT / "klbq"
CLEAN_KB_DIR = WIKI_ROOT / "clean_kb"

# Categories to exclude to prevent fanfic hallucinations and patch/UI table bloat
EXCLUDED_CATEGORIES = {
    "公告资讯",
    "官方视频",
    "画廊",
    "语音台词",
    "玩家装饰",
    "小玩具",
    "超弦体卡组分享",
    "晶源体卡组分享",
    "游戏历史",
    "角色相关",  # 声优全履历表（含大量其他ACG作品，极易污染向量与检索）
    "赫尔墨斯",  # 历期卡池抽卡记录
    "帮助",
    "模板",
    "模板文档",
    "弃用",
    "嵌入页面",
    "其它内容存档",
    "高校赛",
    "魔卡杯",
    "官方赛事",
    "玩法分享",
}

EXCLUDED_TITLE_RE = re.compile(r"(筛选|图鉴|模拟器|表情包)")

EXCLUDED_EXACT_TITLES = {
    "角色时装筛选",
    "武器外观筛选",
    "角色筛选",
    "武器筛选",
    "喷漆",
    "基板",
    "勋章",
    "意识重构模拟器",
    "首页",
}

ALLOWED_SUBMISSIONS = {
    "卡拉彼丘世界观总结2.0",
}

# Strong unambiguous Strinova terms -> canonical entity title(s)
STRONG_ENTITY_ALIASES: dict[str, list[str]] = {
    "卡拉彼丘": ["卡拉彼丘世界观总结2.0", "角色阵营"],
    "卡丘": ["卡拉彼丘世界观总结2.0", "角色阵营"],
    "超弦体": ["弦能回路与超弦体", "角色阵营"],
    "弦化": ["卡丘身与逆弦化", "弦能回路与超弦体"],
    "逆弦化": ["卡丘身与逆弦化", "崩溃症"],
    "卡丘身": ["卡丘身与逆弦化"],
    "崩溃症": ["崩溃症", "意识修补法", "轮回治疗法"],
    "轮回计划": ["轮回治疗法", "欧泊（PUS）"],
    "轮回治疗": ["轮回治疗法"],
    "意识修补": ["意识修补法", "星庇所"],
    "意识修复": ["意识修补法", "星庇所"],
    "锚定巡查": ["引航者与锚定巡查"],
    "巴布洛": ["巴布洛晶体"],
    "巴布洛晶体": ["巴布洛晶体"],
    "真实荒野": ["真实荒野"],
    "科摩斯塔": ["科摩斯塔"],
    "意识海": ["意识海"],
    "星庇所": ["星庇所", "纽特朗88区"],
    "星芒咖啡": ["星芒咖啡 ver.23.8.19.62"],
    "星空板": ["星空板与患者档案"],
    "朝露公馆": ["星绘的过去·朝露公馆"],
    "88区": ["纽特朗88区", "星庇所"],
    "纽特朗": ["纽特朗88区", "乌尔比诺（Urbino）"],
    "埃利蒙德": ["欧泊（PUS）", "卡拉彼丘世界观总结2.0"],
    # Factions
    "欧泊": ["欧泊（PUS）", "角色阵营"],
    "PUS": ["欧泊（PUS）"],
    "乌尔比诺": ["乌尔比诺（Urbino）", "角色阵营"],
    # Characters & gamer nicknames (unambiguous)
    "星绘": ["星绘·我是谁", "星绘"],
    "星理恵": ["星绘·我是谁", "星绘"],
    "Celestia": ["星绘·我是谁", "星绘"],
    "守护星芒": ["星绘"],
    "星空之门": ["星绘"],
    "塑甲星芒": ["星绘"],
    "北极星": ["北极星", "星绘"],
    "心夏": ["心夏·欧泊的旧友", "心夏"],
    "米雪儿": ["米雪儿·李·萌新搜查官", "米雪儿·李"],
    "米雪儿·李": ["米雪儿·李·萌新搜查官", "米雪儿·李"],
    "火力大喵": ["米雪儿·李"],
    "香奈美": ["香奈美·灵魂歌姬", "香奈美"],
    "奥黛丽": ["奥黛丽·格罗夫"],
    "奥黛丽·格罗夫": ["奥黛丽·格罗夫"],
    "白墨": ["白墨·乌尔比诺盟主", "白墨"],
    "芙拉薇娅": ["芙拉薇娅·复眼之蝶", "芙拉薇娅"],
    "芙拉维娅": ["芙拉薇娅·复眼之蝶", "芙拉薇娅"],
    "拉薇": ["拉薇"],
    "梅瑞狄斯": ["梅瑞狄斯"],
    "伊薇特": ["伊薇特"],
    "蕾欧娜": ["蕾欧娜"],
    "玛德蕾娜": ["玛德蕾娜·利里"],
    "加拉蒂亚": ["加拉蒂亚·利里"],
    "珐格兰丝": ["珐格兰丝"],
    "绯莎": ["绯莎"],
    "艾卡": ["艾卡"],
    "忧雾": ["忧雾"],
    "玛拉": ["玛拉"],
    # Maps
    "风曳镇": ["风曳镇"],
    "88区地图": ["88区"],
    "欧拉港口": ["欧拉港口"],
    "科斯迷特": ["科斯迷特"],
    "空间实验室": ["空间实验室"],
    "奥卡努斯": ["奥卡努斯"],
    "亚克萨工厂": ["亚克萨工厂"],
    "柯西街区": ["柯西街区"],
}

# Ambiguous short terms that ONLY trigger Strinova lore when paired with game context cues
CONTEXTUAL_ENTITY_ALIASES: dict[str, list[str]] = {
    "信": ["信·黎明之手", "信"],
    "明": ["明"],
    "令": ["令"],
    "汐": ["汐"],
    "千代": ["千代"],
    "诺诺": ["诺诺"],
    "剪刀手": ["剪刀手（Scissors）", "角色阵营"],
    "引航者": ["引航者·前辈", "引航者与锚定巡查"],
    "大狙": ["香奈美", "心夏"],
    "猫猫": ["米雪儿·李"],
}

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:\./|https?://wiki\.biligame\.com)[^)]+\)")
REPEATED_SPAN_RE = re.compile(r"(.{4,160}?)\1+")
NOISE_LINE_SET = {
    "×",
    "- 模型正面",
    "- 模型背面",
    "- 立绘",
    "模型正面",
    "模型背面",
    "立绘",
}


def strip_frontmatter(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[end + 5 :]
    return text


def dedup_line(line: str) -> str:
    """Fix MediaWiki dual desktop/mobile span duplication inside scraped lines/table cells."""
    if "|" in line and not line.lstrip().startswith("| ---"):
        cells = line.split("|")
        cleaned_cells = []
        for c in cells:
            s = c.strip()
            if len(s) >= 8:
                s = REPEATED_SPAN_RE.sub(r"\1", s)
            cleaned_cells.append(s)
        non_empty = [c for c in cleaned_cells if c]
        if not non_empty:
            return ""
        return " | ".join(non_empty)
    if len(line.strip()) >= 8:
        return REPEATED_SPAN_RE.sub(r"\1", line)
    return line


def clean_markdown(text: str, *, strip_italics_opinion: bool = False) -> str:
    body = strip_frontmatter(text).replace("\r\n", "\n")
    body = MD_LINK_RE.sub(r"\1", body)

    out_lines: list[str] = []
    blank_run = 0
    for raw_line in body.splitlines():
        s = raw_line.strip()
        if s in NOISE_LINE_SET:
            continue
        if re.fullmatch(r"\|\s*(\|\s*)+", s) or re.fullmatch(
            r"\|\s*---(\s*\|\s*---)*\s*\|?", s
        ):
            continue
        if strip_italics_opinion:
            if s.startswith("*") and s.endswith("*") and not s.startswith("**"):
                continue
            if "本文章由" in s or "写在正文之前" in s or "秋月不会解梦" in s:
                continue

        cleaned = dedup_line(raw_line).rstrip()
        if not cleaned.strip():
            blank_run += 1
            if blank_run <= 1:
                out_lines.append("")
            continue
        blank_run = 0
        out_lines.append(cleaned)

    return "\n".join(out_lines).strip()


EXCLUDED_SECTION_RE = re.compile(r"(更新改动历史|角色语音|画廊|相关图片)")


def split_sections(
    title: str, category: str, md_text: str, max_chars: int = 1300
) -> list[dict[str, str]]:
    """Split a cleaned page into self-contained sections on line boundaries without mid-sentence truncation."""
    sections: list[dict[str, str]] = []
    curr_h2 = "概览"
    curr_h3 = ""
    buf: list[str] = []

    def flush():
        if not buf:
            return
        raw = "\n".join(buf).strip()
        buf.clear()
        if len(raw) < 12:
            return
        if EXCLUDED_SECTION_RE.search(curr_h2) or EXCLUDED_SECTION_RE.search(curr_h3):
            return
        sec_path = f"{curr_h2} > {curr_h3}" if curr_h3 else curr_h2
        header = f"【{category} | {title} | {sec_path}】"

        # Split oversized sections strictly along line boundaries so no sentence is ever cut in half
        pieces: list[str] = []
        cur_lines: list[str] = []
        cur_len = 0
        for ln in raw.splitlines():
            ln_len = len(ln) + 1
            if cur_lines and cur_len + ln_len > max_chars:
                pieces.append("\n".join(cur_lines).strip())
                # Keep last 2 non-empty lines as context overlap
                overlap = [x for x in cur_lines if x.strip()][-2:]
                cur_lines = list(overlap)
                cur_len = sum(len(x) + 1 for x in cur_lines)
            cur_lines.append(ln)
            cur_len += ln_len
        if cur_lines:
            pieces.append("\n".join(cur_lines).strip())

        for piece in pieces:
            if piece:
                sections.append(
                    {
                        "title": title,
                        "category": category,
                        "section": sec_path,
                        "content": f"{header}\n{piece}",
                    }
                )

    for line in md_text.splitlines():
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            flush()
            curr_h2 = line[3:].strip()
            curr_h3 = ""
        elif line.startswith("### "):
            flush()
            curr_h3 = line[4:].strip()
        else:
            buf.append(line)
    flush()
    return sections


def read_notes(path: Path) -> list[dict[str, str]]:
    notes = json.loads(path.read_text(encoding="utf-8"))
    if not notes:
        raise ValueError(f"No notes in {path}")
    chunks = []
    for note in notes:
        title, body = note["title"].strip(), note["body"].strip()
        if not title or not body:
            raise ValueError(f"Incomplete entry in {path}")
        chunks.append(
            {
                "title": title,
                "category": "星绘诊疗笔记(主观记忆)",
                "section": "核心认知",
                "content": f"【星绘的个人诊疗笔记 | {title}】\n{body}",
            }
        )
    return chunks


def build_all(source: Path, output: Path, notes: Path) -> dict[str, Any]:
    source = source.resolve()
    index_data = json.loads((source / "index.json").read_text(encoding="utf-8"))
    pages = index_data["pages"]
    if not pages or len(pages) != index_data["page_count"]:
        raise ValueError("Empty snapshot or page_count mismatch")
    for page in pages:
        path = (source / page["file"]).resolve()
        if (
            not path.is_relative_to(source / "pages")
            or not path.is_file()
            or not page["title"].strip()
        ):
            raise ValueError(f"Missing or invalid indexed page: {page['file']}")
    output.mkdir(parents=True, exist_ok=True)
    all_chunks: list[dict[str, str]] = []
    grouped_md: dict[str, list[str]] = {
        "01_星绘核心档案与剧情.md": [],
        "02_世界观与阵营设定.md": [],
        "03_超弦体角色档案.md": [],
        "04_角色剧情与通讯.md": [],
        "05_地图与武器道具.md": [],
    }

    # 1. Tier-0 curated notes
    curated = read_notes(notes)
    all_chunks.extend(curated)
    if curated:
        grouped_md["01_星绘核心档案与剧情.md"].extend(c["content"] for c in curated)

    kept_pages = 0
    skipped_pages = 0

    for item in pages:
        title = str(item.get("title", "")).strip()
        cats = set(item.get("categories", []))
        file_rel = item["file"]

        if title in EXCLUDED_EXACT_TITLES or EXCLUDED_TITLE_RE.search(title):
            skipped_pages += 1
            continue
        if "投稿作品" in cats and title not in ALLOWED_SUBMISSIONS:
            skipped_pages += 1
            continue
        if cats & EXCLUDED_CATEGORIES and title not in ALLOWED_SUBMISSIONS:
            skipped_pages += 1
            continue

        fp = source / file_rel

        raw_text = fp.read_text(encoding="utf-8", errors="replace")
        cleaned = clean_markdown(
            raw_text, strip_italics_opinion=(title in ALLOWED_SUBMISSIONS)
        )
        if len(cleaned) < 30:
            skipped_pages += 1
            continue

        kept_pages += 1
        primary_cat = (
            "世界观设定"
            if title in ALLOWED_SUBMISSIONS or title == "角色阵营"
            else next(iter(item.get("categories", ["其他"])), "其他")
        )
        page_chunks = split_sections(title, primary_cat, cleaned)
        all_chunks.extend(page_chunks)

        rendered_page = f"# {title}\n\n{cleaned}\n"
        if "星绘" in title:
            grouped_md["01_星绘核心档案与剧情.md"].append(rendered_page)
        elif (
            title in ALLOWED_SUBMISSIONS
            or title == "角色阵营"
            or "赛季剧情" in cats
            or "剧情故事" in cats
        ):
            grouped_md["02_世界观与阵营设定.md"].append(rendered_page)
        elif "超弦体" in cats or "档案馆" in cats:
            grouped_md["03_超弦体角色档案.md"].append(rendered_page)
        elif (
            "角色剧情" in cats
            or "卡丘通讯" in cats
            or "誓约" in cats
            or "活动剧情" in cats
        ):
            grouped_md["04_角色剧情与通讯.md"].append(rendered_page)
        else:
            grouped_md["05_地图与武器道具.md"].append(rendered_page)

    for fname, blocks in grouped_md.items():
        if blocks:
            (output / fname).write_text("\n\n---\n\n".join(blocks), encoding="utf-8")

    # 2. Build SQLite FTS5 + Entity index
    if not kept_pages:
        raise ValueError("No usable Wiki articles after filtering")
    target = output / "strinova_lore.sqlite3"
    with tempfile.TemporaryDirectory(dir=output) as work:
        candidate = Path(work) / target.name
        with closing(sqlite3.connect(candidate)) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE lore_chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    section TEXT NOT NULL,
                    priority INTEGER NOT NULL DEFAULT 1,
                    content TEXT NOT NULL
                );
                CREATE INDEX idx_lore_title ON lore_chunks(title, priority);
                CREATE VIRTUAL TABLE lore_fts USING fts5(
                    title, category, section, content,
                    tokenize='unicode61'
                );
                CREATE TABLE entity_aliases (
                    alias TEXT NOT NULL,
                    target_title TEXT NOT NULL,
                    strong INTEGER NOT NULL DEFAULT 1
                );
                CREATE INDEX idx_alias ON entity_aliases(alias);
                """
            )
            for ch in all_chunks:
                prio = (
                    0
                    if "星绘诊疗笔记" in ch["category"]
                    else (1 if ch["category"] in ("超弦体", "世界观设定") else 2)
                )
                cur = conn.execute(
                    "INSERT INTO lore_chunks(title, category, section, priority, content) VALUES (?,?,?,?,?)",
                    (ch["title"], ch["category"], ch["section"], prio, ch["content"]),
                )
                conn.execute(
                    "INSERT INTO lore_fts(rowid, title, category, section, content) VALUES (?,?,?,?,?)",
                    (
                        cur.lastrowid,
                        ch["title"],
                        ch["category"],
                        ch["section"],
                        ch["content"],
                    ),
                )
            for alias, titles in STRONG_ENTITY_ALIASES.items():
                for t in titles:
                    conn.execute(
                        "INSERT INTO entity_aliases(alias, target_title, strong) VALUES (?,?,1)",
                        (alias, t),
                    )
            for alias, titles in CONTEXTUAL_ENTITY_ALIASES.items():
                for t in titles:
                    conn.execute(
                        "INSERT INTO entity_aliases(alias, target_title, strong) VALUES (?,?,0)",
                        (alias, t),
                    )
            conn.execute("INSERT INTO lore_fts(lore_fts) VALUES('integrity-check')")
            if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("SQLite integrity check failed")
        candidate.replace(target)

    return {
        "kept_pages": kept_pages,
        "skipped_pages": skipped_pages,
        "total_chunks": len(all_chunks),
        "curated_notes": len(curated),
        "clean_md_files": {
            f: (output / f).stat().st_size for f in grouped_md if (output / f).exists()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=KLBQ_DIR,
        help="Directory with index.json and pages/",
    )
    parser.add_argument(
        "--output", type=Path, default=CLEAN_KB_DIR, help="Local preview directory"
    )
    parser.add_argument("--notes", type=Path, default=WIKI_ROOT / "notes.json")
    parser.add_argument(
        "--install",
        action="store_true",
        help="Also replace the plugin database in data/",
    )
    args = parser.parse_args()
    result = build_all(args.source, args.output, args.notes)
    if args.install:
        dest = WIKI_ROOT.parent / "data" / "strinova_lore.sqlite3"
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            copy = Path(work) / dest.name
            shutil.copyfile(args.output / dest.name, copy)
            copy.replace(dest)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
