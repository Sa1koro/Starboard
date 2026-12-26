#!/usr/bin/env python3
"""Build the SQLite knowledge base from a Wiki snapshot and the curated notes."""

from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

WIKI_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = WIKI_ROOT / "raw"
BUILD_DIR = WIKI_ROOT / "build"
BUNDLED_DATABASE = WIKI_ROOT.parent / "data" / "strinova_lore.sqlite3"
NOTES_CATEGORY = "星绘诊疗笔记(主观记忆)"
COMMUNITY_CATEGORY = "玩家用语"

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
    "相关周边",
}

# MediaWiki tags a page with this when an embedded file is broken. It is not a topic.
MAINTENANCE_CATEGORY = "含有受损文件链接的页面"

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
    # Forms, title lists and site pages
    "WIKI反馈版",
    "NSG同好社",
    "帮助:用户组权限说明",
    "投稿作品",
    "公告资讯",
    "官方视频",
    "官方四格漫画",
    "壁纸",
    "剧情故事",
    # Recipes, spreadsheets and templates whose columns lost their meaning
    "战斗模式/弦溯战线/工坊",
    "主武器理论数据表",
    "角色平衡数据",
    "印迹移动端",
    "极限推进模式载具外观",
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
    "星弦甲生": ["星绘"],
    "北极星": ["北极星", "星绘"],
    "心夏": ["心夏·欧泊的旧友", "心夏"],
    "米雪儿": ["米雪儿·李·萌新搜查官", "米雪儿·李"],
    "米雪儿·李": ["米雪儿·李·萌新搜查官", "米雪儿·李"],
    "喵喵卫士": ["米雪儿·李"],
    "火力大喵": ["米雪儿·李"],
    "破晓帷幕": ["令"],  # Not the weapon 破晓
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
    "梗百科": ["梗百科"],
    "捅似你喵": ["梗百科", "喵言喵语"],
    "你压力我也没用喵": ["喵言喵语"],
    "你喷我也没用喵": ["喵言喵语"],
    "凑齐人数开游戏喵": ["喵言喵语"],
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
    "萌萌人": ["梗百科"],
    "枪男": ["梗百科"],
    "纸片人": ["梗百科"],
    "果咩内": ["梗百科"],
    "哪些梗": ["梗百科"],
    "社区梗": ["梗百科"],
    "玩家梗": ["梗百科"],
}

MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:\./|https?://wiki\.biligame\.com)[^)]+\)")
REPEATED_SPAN_RE = re.compile(r"(.{4,160}?)\1+")
TABLE_RULE_RE = re.compile(r"\|\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)*\|?")
# A bold line of its own. Bold sentences are emphasis, except episode titles like EP1：？？？
HEADING_RE = re.compile(r"\*\*(?:EP\d+[^*\n]*|[^*\n]{0,40}[^*\n。！？…])\*\*")
KANA_RE = re.compile(r"[\u3040-\u30ff]")
HAN_RE = re.compile(r"[\u4e00-\u9fff]")

# Scraped buttons, widget script names and collapsible captions.
NOISE_LINE_RE = re.compile(
    r"×|-|—+|`{3}.*|展开|折叠|展示更多|查看奖励|\+关注|B站公告(?:官网公告)?"
    r"|(?:- )?(?:模型[正背]面|立绘)|- 被击倒求救表情\d*"
    r"|(?:\*\*)?MediaWiki:\S+|.{0,16}展开/折叠"
)
# Links to sibling pages and captions of tabs whose text is already labelled.
TAB_RE = re.compile(
    r"技能(?:描述|视频演示|解析|数值)|(?:初识|羁绊|生日|誓约)剧情\d*"
    r"|PC端|移动端|Live|武器|语音|誓约|画廊|档案馆|卡丘通讯|印迹|成就"
)

# 身份**守护星芒** or 射速`666` RPM
STYLED_VALUE_RE = re.compile(
    r"^([^\s*：:`，。-](?:[^*：:`，。]{0,10}[^\s*：:`，。])?)(?:\*\*([^*]+)\*\*|`([^`]+)`( \S{1,4})?)$"
)

SKILL_KINDS = ("主动技能", "被动技能", "终极技能", "战术技能")
SKILL_HEADING_RE = re.compile(rf"^\*\*({'|'.join(SKILL_KINDS)})\*\*\n?", re.M)
MODES = "爆破入侵|极限推进|晶能冲突|大头乱斗|弦区争夺|晶源感染|枪王乱斗"
MODE_LABEL_RE = re.compile(rf"(?:{MODES})(?:/(?:{MODES}))*(?:-变化)?")
LEVEL_LABEL_RE = re.compile(r"- \d+级(?:：免费)?")
UPGRADE_TABS = "展开全部属性变化"


def strip_frontmatter(text: str) -> str:
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            return text[end + 5 :]
    return text


def dedup_line(line: str) -> str:
    """Fix MediaWiki dual desktop/mobile span duplication inside one scraped line or cell."""
    if len(line.strip()) >= 8:
        return REPEATED_SPAN_RE.sub(r"\1", line)
    return line


def table_lines(block: list[str]) -> list[str]:
    """Rewrite a scraped table as `键：值` or `角色：台词` lines.

    Column names become one 〔A｜B｜C〕 line. A row with only its first cell filled captions
    the row below, or has no value when another such row follows. A Japanese line that
    repeats the Chinese line above it is dropped.
    """
    rows = [
        [dedup_line(c.strip()) for c in r.removeprefix("|").removesuffix("|").split("|")]
        for r in block
        if not TABLE_RULE_RE.fullmatch(r)
    ]
    out: list[str] = []
    if rows and len(rows[0]) > 2 and all(rows[0]):
        out.append(f"〔{'｜'.join(rows.pop(0))}〕")
    caption = spoken = ""
    for cells in rows:
        filled = [c for c in cells if c]
        if not filled:
            spoken = ""
            continue
        if len(cells) > 1 and cells[0] and len(filled) == 1:
            caption = cells[0]
            if HEADING_RE.fullmatch(caption):
                out.append(caption)
                caption = ""
            continue
        key = cells[0] if len(filled) > 1 and "：" not in cells[0] else ""
        text = "；".join(filled[1:] if key else filled)
        if not (cells[0] or caption) and KANA_RE.search(text) and HAN_RE.search(spoken):
            continue
        spoken = "" if KANA_RE.search(text) else text
        if caption in SKILL_KINDS and key:
            key = f"{caption}·{key}"
        elif caption and key:
            out.append(caption)
        key = key or caption
        caption = ""
        out.append(f"{key.strip('*').rstrip('：')}：{text}" if key else text)
    if caption:
        out.append(caption)
    return out


def tidy_line(line: str) -> str:
    """Keep the label and the value of a styled line, drop the decoration around them."""
    line = re.sub(r"^#{4,} (.+)$", r"**\1**", line)
    if HEADING_RE.fullmatch(line):
        return line
    line = re.sub(r"^[A-Z][A-Z /&\-]{2,}(?:\*([^*]+)\*| / (.+))$", r"\1\2", line)
    line = re.sub(STYLED_VALUE_RE, r"\1：\2\3\4", line)
    return line.replace("**", "").replace(" ▾", "：")


def name_tabs(lines: list[str]) -> list[str]:
    """Put the caption of each tab above its own panel.

    The snapshot lists all captions first and the panels after them. Only an equal number of
    tables, or of lists for `等级1印迹` and the like, shows which caption belongs where.
    """
    out: list[str] = []
    i = 0
    while i < len(lines):
        end = i
        while end < len(lines) and re.match(r"- (?!\[)", lines[end]):
            end += 1
        captions = [x[2:].strip() for x in lines[i:end]]
        levels = all(re.fullmatch(r"等级\d(?:印迹|成就)", x) for x in captions)
        starts = []
        for j in range(end, len(lines)) if len(captions) > 1 else ():
            if lines[j].startswith("#") or (lines[j].startswith("- ") and not levels):
                break
            mark = "- " if levels else "|"
            if lines[j].startswith(mark) and not lines[j - 1].strip():
                starts.append(j)
        if starts and len(starts) == len(captions):
            out.append("")
            for caption, start, stop in zip(captions, starts, [*starts[1:], starts[-1] + 1]):
                out.extend([*lines[end:start], f"**{caption.strip('*')}**", *lines[start:stop]])
                end = stop
            i = end
        else:
            out.extend(lines[i : max(end, i + 1)])
            i = max(end, i + 1)
    return out


def drop_links(lines: list[str], title: str) -> list[str]:
    """Remove bullet runs that only name the page, its siblings or its tabs. Join long lists of names."""
    names = {title, title.split("/")[0], title.split("·")[0]}
    out: list[str] = []
    run: list[str] = []
    for line in [*lines, ""]:
        if line.startswith("- "):
            run.append(line)
            continue
        known = [x[2:].strip() in names or bool(TAB_RE.fullmatch(x[2:].strip())) for x in run]
        # The first link on a weapon page names its owner.
        if len(run) > 1 and (all(known) or len(run) > 3 and all(known[1:])):
            run = []
        elif len(run) > 4 and all(len(x) < 16 and "：" not in x for x in run):
            run = ["- " + "、".join(x[2:].strip() for x in run)]
        out.extend(run)
        run = []
        out.append(line)
    return out[:-1]


def fold_items(lines: list[str]) -> list[str]:
    """Join a bullet and its short indented details, so that no chunk cuts an entry in half."""
    out: list[str] = []
    nested = False
    for line in lines:
        detail = line.strip()
        item = out[-1] if out else ""
        if not (line.startswith("  ") and item.startswith("- ") and len(item + detail) < 300):
            out.append(line)
            nested = False
            continue
        listed = detail.startswith("- ")
        if item[-1] in "：；。！？":
            mark = ""
        elif "：" not in item:
            mark = "："
        else:
            mark = "、" if nested and listed else "；"
        out[-1] += mark + detail.removeprefix("- ")
        nested = listed
    return out


def group_skills(text: str) -> str:
    """Put the explanation and the numbers of one skill together under its name."""
    intro, *parts = SKILL_HEADING_RE.split(text)
    names = dict(re.findall(rf"^({'|'.join(SKILL_KINDS)})·(.+?)：", intro, re.M))
    skills: dict[str, list[str]] = {}
    for kind, body in zip(parts[::2], parts[1::2]):
        skills.setdefault(kind, []).append(body.strip())
    for kind, bodies in skills.items():
        name = f"{kind}·{names[kind]}" if kind in names else kind
        intro += "\n".join([f"**{name}**", *filter(None, bodies)]) + "\n"
    return intro


def compact_upgrades(text: str) -> str:
    """Write one line per upgrade. Later modes list only what differs from the first mode."""
    if re.match(r".*弦能增幅网络存档", text):
        return ""
    head, tabs, body = text.partition(UPGRADE_TABS)
    if not tabs:
        head, body = "", text
    modes = re.findall(r"^- (.+模式)$", head, re.M)
    notes = [x for x in head.splitlines() if x[2:] not in modes and "已拆分至" not in x]
    body = re.sub(r"^(\d{3})\n(觉醒\d)：\n(.+)\n", r"\2·\3（\1）：", body, flags=re.M)

    rows = [x for x in body.splitlines() if x]
    items: list[list[str]] = []
    group = ""
    for i, row in enumerate(rows):
        following = rows[i + 1 : i + 3] + ["", ""]
        if following[0].isdigit():
            items.append([f"{group}·{row}（消耗{following[0]}）" if group else row])
        elif following[1].isdigit() and not re.search(r"[：→]|^- |^ ", row):
            group = row
        elif row.startswith("觉醒") or row in ("可用武器", "超弦体数值"):
            items.append([row])
        elif items and not row.isdigit():
            items[-1].append(row.strip(" -"))

    blocks: list[list[str]] = [[]]
    for label, *values in items:
        blocks[-1].append("：".join(filter(None, [label, "；".join(values)])).replace("：；", "："))
        if label == "超弦体数值":
            blocks.append([])
    blocks = [b for b in blocks if b]
    if len(blocks) != max(1, len(modes)):
        raise ValueError(f"Upgrade modes {modes} do not match {len(blocks)} blocks")
    out = notes + ([f"**{modes[0]}**"] if modes else []) + blocks[0]
    for mode, block in zip(modes[1:], blocks[1:]):
        changed = [x for x in block if x not in blocks[0]]
        out.append(f"**{mode}**")
        out.append(f"除以下各项外与{modes[0]}相同" if changed else f"与{modes[0]}相同")
        out.extend(changed)
    return "\n".join(out) + "\n"


def clean_markdown(
    text: str, *, strip_italics_opinion: bool = False, title: str = ""
) -> str:
    body = strip_frontmatter(text).replace("\r\n", "\n")
    body = body.replace("\u00a0", " ").replace("\u200b", "")
    body = MD_LINK_RE.sub(r"\1", "\n".join(name_tabs(body.splitlines())))
    # One dialogue template stayed unexpanded: {{卡丘通讯/对话|对话|角色|台词
    body = re.sub(r"^\{\{[^|\n]+\|对话\|([^|\n]+)\|", r"\1：", body, flags=re.M)
    # Lyrics belong to their authors and are no setting. The titles and credits stay.
    body = re.sub(r"^.{0,16}歌词展开/折叠\n.*?(?=^[#-]|\Z)", "", body, flags=re.M | re.S)

    lines: list[str] = []
    table: list[str] = []
    for raw_line in [*body.splitlines(), ""]:
        s = raw_line.strip()
        if s.startswith("|"):
            table.append(s)
            continue
        if table:
            rows = table_lines(table)
            table = []
            label = next((x for x in reversed(lines) if x), "")
            if MODE_LABEL_RE.fullmatch(label) or LEVEL_LABEL_RE.fullmatch(label):
                # Numbers stay on the same line as the game mode or level they apply to.
                while lines.pop() != label:
                    pass
                rows = [f"{label}：" + "；".join(x.replace("：", " ", 1) for x in rows)]
            lines.extend(rows)
        if strip_italics_opinion:
            if s.startswith("*") and s.endswith("*") and not s.startswith("**"):
                continue
            if "本文章由" in s or "写在正文之前" in s or "秋月不会解梦" in s:
                continue
        lines.append(dedup_line(raw_line).rstrip())

    out: list[str] = []
    columns = ""
    for line in drop_links(lines, title):
        if not line or NOISE_LINE_RE.fullmatch(line.strip()):
            continue
        line = tidy_line(line)
        if line.startswith("〔"):
            if line == columns:
                continue
            columns = line
        elif line.startswith("#") or HEADING_RE.fullmatch(line):
            columns = ""
        # Templates often render a desktop and a mobile copy of the same line.
        if not out or line != out[-1]:
            out.append(line)
    cleaned = "\n".join(fold_items(out)) + "\n"
    for spread, joined in (
        (r"可用武器\n(.+)\n(.+)\n\1\n(.+)\n(.+)\n\3", r"可用武器：\1（\2）、\3（\4）"),
        (r"(\d+) 米\n头部：(.+)\n上肢：(.+)\n下肢：(.+)", r"\1米：头部\2；上肢\3；下肢\4"),
    ):
        cleaned = re.sub(f"^{spread}$", joined, cleaned, flags=re.M)
    for section, rewrite in (("角色技能", group_skills), ("弦能增幅网络", compact_upgrades)):
        cleaned = re.sub(
            rf"(?<=^## {section}\n).*?(?=^## |\Z)",
            lambda m, rewrite=rewrite: rewrite(m[0]),
            cleaned,
            flags=re.M | re.S,
        )
    return cleaned.strip()


EXCLUDED_SECTION_RE = re.compile(r"(更新改动历史|角色语音|画廊|相关图片|武器准镜样式)")


def pack_lines(lines: list[str], max_chars: int, overlap: bool) -> list[str]:
    """Pack lines into pieces without cutting one. Bold headings stay with their text.

    A piece that starts inside a heading or a table repeats that heading or the column names.
    With overlap it also repeats the last line of a story.
    """
    blocks: list[list[str]] = [[]]
    for line in lines:
        if HEADING_RE.fullmatch(line) and not all(map(HEADING_RE.fullmatch, blocks[-1])):
            blocks.append([])
        blocks[-1].append(line)

    def size(part: list[str]) -> int:
        return sum(len(x) + 1 for x in part)

    pieces: list[list[str]] = [[]]
    for block in blocks:
        total = size(block)
        if pieces[-1] and size(pieces[-1]) + total > max_chars:
            pieces.append([])
        if total <= max_chars:
            pieces[-1].extend(block)
            continue
        target = total / math.ceil(total / max_chars)
        heading = next((x for x in reversed(block) if HEADING_RE.fullmatch(x)), "")
        columns = ""
        for i, line in enumerate(block):
            filled = size(pieces[-1])
            # The awakenings of a skill go with its numbers rather than with its basics.
            due = target * 0.6 if line.startswith("觉醒") else target
            if filled + size(block[i:]) > max_chars and (
                filled >= due or filled + len(line) >= max_chars
            ):
                previous = pieces[-1][-1]
                pieces.append([f"{heading}（续）"] if heading else [])
                if columns:
                    pieces[-1].append(columns)
                elif overlap and len(previous) <= 120 and previous[-1] in "。！？…”」）~":
                    pieces[-1].append(previous)
            if line.startswith("〔"):
                columns = line
            elif "：" not in line:
                columns = ""
            pieces[-1].append(line)
    return ["\n".join(piece).strip() for piece in pieces]


def split_sections(
    title: str, category: str, md_text: str, max_chars: int = 800
) -> list[dict[str, str]]:
    """Split a cleaned page into self-contained sections on line boundaries without mid-sentence truncation."""
    sections: list[dict[str, str]] = []
    curr_h2 = "概览"
    curr_h3 = ""
    buf: list[str] = []

    def flush():
        lines = "\n".join(buf).strip().splitlines()
        buf.clear()
        if sum(map(len, lines)) < 5:
            return
        if EXCLUDED_SECTION_RE.search(curr_h2) or EXCLUDED_SECTION_RE.search(curr_h3):
            return
        sec_path = f"{curr_h2} > {curr_h3}" if curr_h3 else curr_h2
        overlap = curr_h2 not in ("角色技能", "弦能增幅网络")
        for piece in pack_lines(lines, max_chars, overlap):
            sections.append(
                {
                    "title": title,
                    "category": category,
                    "section": sec_path,
                    "content": f"【{category} | {title} | {sec_path}】\n{piece}",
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
                "category": NOTES_CATEGORY,
                "section": "核心认知",
                "content": f"【星绘的个人诊疗笔记 | {title}】\n{body}",
            }
        )
    return chunks


def skip_reason(title: str, categories: list[str]) -> str:
    """Say why a page stays out of the database. Empty when nothing excludes it."""
    if title in EXCLUDED_EXACT_TITLES:
        return "标题在排除名单里"
    if match := EXCLUDED_TITLE_RE.search(title):
        return f"标题含「{match[0]}」"
    if title in ALLOWED_SUBMISSIONS:
        return ""
    excluded = [c for c in categories if c == "投稿作品" or c in EXCLUDED_CATEGORIES]
    return f"分类「{excluded[0]}」" if excluded else ""


def read_community(path: Path, chunks: list[dict[str, str]]) -> list[tuple[str, str, int]]:
    """Append player usage after Wiki pages so existing passage IDs stay stable."""
    pages = {chunk["title"] for chunk in chunks}
    aliases = []
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not entries:
        raise ValueError(f"No player terms in {path}")
    for entry in entries:
        title = entry["title"].strip()
        lines = [line.strip() for line in entry["lines"]]
        if not title or title in pages or not lines or not all(lines):
            raise ValueError(f"Invalid player entry: {title}")
        body = "\n".join(f"- {line}" for line in lines)
        if len(body) > 800:
            raise ValueError(f"Split long player entry: {title}")
        pages.add(title)
        chunks.append({
            "title": title,
            "category": COMMUNITY_CATEGORY,
            "section": "社区用法",
            "content": f"【{COMMUNITY_CATEGORY} | {title}】\n{body}",
        })
        for group, strong in (("strong", 1), ("contextual", 0)):
            for word, targets in entry[group].items():
                if not word.strip() or not set(targets) <= pages:
                    raise ValueError(f"Invalid player alias: {word} → {targets}")
                aliases.extend((word, target, strong) for target in [title, *targets])
    return aliases


def build_all(
    source: Path, output: Path, notes: Path, *, community: Path | None = WIKI_ROOT / "community.json"
) -> dict[str, Any]:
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

    # 1. Tier-0 curated notes
    curated = read_notes(notes)
    all_chunks.extend(curated)

    kept_pages = 0
    skipped_pages = 0

    for item in pages:
        title = str(item.get("title", "")).strip()
        topics = [c for c in item.get("categories", []) if c != MAINTENANCE_CATEGORY]
        if skip_reason(title, topics):
            skipped_pages += 1
            continue

        raw_text = (source / item["file"]).read_text(encoding="utf-8", errors="replace")
        cleaned = clean_markdown(
            raw_text, strip_italics_opinion=(title in ALLOWED_SUBMISSIONS), title=title
        )
        if len(cleaned) < 30:
            skipped_pages += 1
            continue

        kept_pages += 1
        primary_cat = (
            "世界观设定"
            if title in ALLOWED_SUBMISSIONS or title == "角色阵营"
            else next(iter(topics), "其他")
        )
        all_chunks.extend(split_sections(title, primary_cat, cleaned))

    # 2. Build SQLite FTS5 + Entity index
    if not kept_pages:
        raise ValueError("No usable Wiki articles after filtering")
    player_aliases = read_community(community, all_chunks) if community else []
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
                    if ch["category"] == NOTES_CATEGORY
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
            conn.executemany(
                "INSERT INTO entity_aliases(alias, target_title, strong) VALUES (?,?,?)",
                player_aliases,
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
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=RAW_DIR,
        help="Directory with index.json and pages/",
    )
    parser.add_argument(
        "--output", type=Path, default=BUILD_DIR, help="Where to put the candidate database"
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
        dest = BUNDLED_DATABASE
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as work:
            copy = Path(work) / dest.name
            shutil.copyfile(args.output / dest.name, copy)
            copy.replace(dest)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
