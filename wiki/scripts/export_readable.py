#!/usr/bin/env python3
"""Export the SQLite knowledge base to Markdown, one file per Wiki page.

The text comes from the database and not from the snapshot, so the files show what the bot reads.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from wiki.scripts.build_clean_kb import (
    BUNDLED_DATABASE,
    COMMUNITY_CATEGORY,
    HEADING_RE,
    NOTES_CATEGORY,
    RAW_DIR,
    WIKI_ROOT,
    skip_reason,
)

READABLE_DIR = WIKI_ROOT / "readable"
OVERVIEW = "总览.md"
NOTES = "星绘笔记.md"
COMMUNITY = "卡丘黑话.md"
ALIASES = "别名表.md"
SKIPPED = "未收录.md"
OTHER = "其他"
FOLDERS = {
    "角色": ("超弦体", "角色", "晶源体", "档案馆", "卡丘通讯", "誓约"),
    "剧情": ("赛季剧情", "剧情故事", "活动剧情", "角色剧情"),
    "武器道具": ("主武器", "副武器", "近战武器", "战术道具"),
    "地图与模式": ("地图", "战斗模式", "玩法介绍", "特别行动", "移动端内容"),
    "世界观": ("世界观设定",),
    OTHER: (),
}

LIST_ITEM_RE = re.compile(r" *(?:-|\d+\.) ")
# Lists, rules and bold headings need an empty line between them and plain text.
OWN_BLOCK_RE = re.compile(rf"{LIST_ITEM_RE.pattern}|-{{3}}$|(?:{HEADING_RE.pattern})(?:（续）)?$")
# 0.75*1 is a product. Two such stars on one line would turn into italics.
PRODUCT_RE = re.compile(r"(?<=\d)\*(?=\w)|(?<=\w)\*(?=\d)")


def link(text: str, path: str) -> str:
    return f"[{text}]({path.replace('`', '%60')})"


def render_text(body: str) -> str:
    """Keep the line breaks of a chunk. Markdown joins adjacent lines unless two spaces end them."""
    out: list[str] = []
    for line in body.split("\n"):
        previous = out[-1] if out else ""
        if line and previous:
            if not (OWN_BLOCK_RE.match(line) or OWN_BLOCK_RE.match(previous)):
                out[-1] += "  "
            elif not (LIST_ITEM_RE.match(line) and LIST_ITEM_RE.match(previous)):
                out.append("")
        out.append(line)
    return PRODUCT_RE.sub(r"\\*", "\n".join(out))


def render_chunks(rows: list[sqlite3.Row]) -> str:
    """Replace the 【category | title | section】 line of each chunk by headings."""
    out: list[str] = []
    section = ""
    for row in rows:
        header, _, body = row["content"].partition("\n")
        heading = row["title"] if row["category"] in (NOTES_CATEGORY, COMMUNITY_CATEGORY) else row["section"]
        if not header.startswith("【") or not header.endswith(f"{heading}】"):
            raise ValueError(f"Unexpected first line in chunk {row['id']}: {header}")
        if heading != section:
            section = heading
            out.append(f"## {heading}")
        out.append(f"#### 片段 {row['id']} · {len(row['content'])} 字")
        out.append(render_text(body))
    return "\n\n".join(out) + "\n"


def size(rows: list[sqlite3.Row]) -> str:
    return f"{len(rows)} 个片段 · {sum(len(r['content']) for r in rows):,} 字"


def render_aliases(aliases: list[sqlite3.Row], targets: dict[str, list[str]]) -> str:
    out = [
        "# 别名表",
        "群友说到左边的词，小绘就去查右边的页面。对应数据库里的 `entity_aliases` 表。",
        "两个字以上的角色名，以及不带「·」的地图、主武器和笔记标题，会在插件启动时自动当作强匹配，不在表里。",
    ]
    for strong, heading, hint in (
        (1, "强匹配", "单独出现就会触发。"),
        (0, "需要语境", "容易和日常用语混淆，同时出现游戏相关的词才触发。"),
    ):
        words: dict[str, list[str]] = defaultdict(list)
        for row in aliases:
            if row["strong"] == strong:
                words[row["alias"]].extend(targets[row["target_title"]])
        table = ["| 别名 | 指向 |", "|---|---|"]
        table += [f"| {word} | {'、'.join(links)} |" for word, links in words.items()]
        out += [f"## {heading}（{len(words)} 个词）", hint, "\n".join(table)]
    return "\n\n".join(out) + "\n"


def render_skipped(pages: list[dict]) -> str:
    reasons: dict[str, list[str]] = defaultdict(list)
    for page in pages:
        reason = skip_reason(page["title"].strip(), page["categories"])
        line = f"- {link(page['title'], '../raw/' + page['file'])}"
        reasons[reason or "清洗后几乎没有正文"].append(line)
    out = [
        "# 未收录的页面",
        f"这 {len(pages)} 页抓到了，但没有任何片段进入数据库，小绘查不到。链接指向原始抓取版。",
        "排除规则写在 [build_clean_kb.py](../scripts/build_clean_kb.py) 里。"
        "一页符合多条规则时只列一条。",
    ]
    for reason, lines in sorted(reasons.items(), key=lambda x: -len(x[1])):
        out += [f"## {reason}：{len(lines)} 页", "\n".join(lines)]
    return "\n\n".join(out) + "\n"


def render_all(database: Path, source: Path) -> dict[str, str]:
    """Return the text of every file by its path below the output folder."""
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        chunks = conn.execute("SELECT * FROM lore_chunks ORDER BY id").fetchall()
        indexed = conn.execute("SELECT count(*) FROM lore_fts").fetchone()[0]
        aliases = conn.execute("SELECT * FROM entity_aliases ORDER BY rowid").fetchall()
    snapshot = json.loads((source / "index.json").read_text(encoding="utf-8"))["pages"]
    sources = {page["title"].strip(): page["file"] for page in snapshot}

    notes = [r for r in chunks if r["category"] == NOTES_CATEGORY]
    community = [r for r in chunks if r["category"] == COMMUNITY_CATEGORY]
    pages: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in chunks:
        if row["category"] not in (NOTES_CATEGORY, COMMUNITY_CATEGORY):
            pages[row["title"]].append(row)
    if unknown := pages.keys() - sources.keys():
        raise ValueError(f"Pages missing from the snapshot: {sorted(unknown)}")

    files = {
        NOTES: "# 星绘笔记\n\n"
        f"{NOTES_CATEGORY} · 优先级 0 · {size(notes)} · 来自 [notes.json](../notes.json)\n\n"
        + render_chunks(notes)
    }
    targets: dict[str, list[str]] = defaultdict(list)
    for title in dict.fromkeys(r["title"] for r in notes):
        targets[title].append(link(f"{title}（笔记）", NOTES))
    if community:
        files[COMMUNITY] = (
            "# 卡丘社区黑话\n\n"
            f"{COMMUNITY_CATEGORY} · {size(community)} · 来自 [community.json](../community.json)\n\n"
            + render_chunks(community)
        )
        for row in community:
            targets[row["title"]].append(link(row["title"], COMMUNITY))

    folder_of = {category: name for name, group in FOLDERS.items() for category in group}
    by_category: dict[str, list[str]] = defaultdict(list)
    for title, rows in pages.items():
        category = rows[0]["category"]
        path = f"{folder_of.get(category, OTHER)}/{Path(sources[title]).name}"
        by_category[category].append(title)
        targets[title].append(link(title, path))
        original = link("对照原始页", "../../raw/" + sources[title])
        files[path] = (
            f"# {title}\n\n{category} · 优先级 {rows[0]['priority']} · {size(rows)} · {original}\n\n"
            + render_chunks(rows)
        )
    files[ALIASES] = render_aliases(aliases, targets)
    skipped = [p for p in snapshot if p["title"].strip() not in pages]
    files[SKIPPED] = render_skipped(skipped)

    summary = ["| 文件夹 | 分类 | 页数 | 片段 | 字数 | 优先级 |", "|---|---|--:|--:|--:|--:|"]
    contents: list[str] = []
    for folder, group in FOLDERS.items():
        if folder == OTHER:
            group = [c for c in by_category if c not in folder_of]
        contents.append(f"## {folder}")
        for category in filter(by_category.get, group):
            titles = by_category[category]
            rows = [r for title in titles for r in pages[title]]
            summary.append(
                f"| {folder} | {category} | {len(titles)} | {len(rows)} "
                f"| {sum(len(r['content']) for r in rows):,} | {rows[0]['priority']} |"
            )
            contents.append(f"### {category}")
            contents.append("\n".join(f"- {targets[t][-1]}：{size(pages[t])}" for t in titles))
    files[OVERVIEW] = "\n\n".join(
        [
            "# 设定库总览",
            "这里是小绘实际读取的 `data/strinova_lore.sqlite3`，由"
            " [export_readable.py](../scripts/export_readable.py) 导出。"
            "请勿手改，下次导出会覆盖。",
            f"抓取的 {len(snapshot)} 页中有 {len(pages)} 页进了数据库，"
            f"[{len(skipped)} 页未收录]({SKIPPED})。另有 [{len(notes)} 条星绘笔记]({NOTES})"
            + (f"和 [{len(community)} 段玩家用语]({COMMUNITY})" if community else "") + "。",
            "\n".join(
                [
                    "| 表 | 行数 | 内容 |",
                    "|---|--:|---|",
                    f"| `lore_chunks` | {len(chunks):,} | 正文片段，小绘每次查到的就是其中几段 |",
                    f"| `lore_fts` | {indexed:,} | 上表的全文索引，内容相同 |",
                    f"| `entity_aliases` | {len(aliases):,} | [别名表]({ALIASES}) |",
                ]
            ),
            "每个页面按数据库里的切块显示。片段编号就是 `lore_chunks.id`。"
            "每段开头的【分类 | 标题 | 小节】改成了标题，其余文字不变。字数包含这个开头。",
            "## 各分类",
            "优先级的数字越小，检索时越靠前。星绘笔记是 0。",
            "\n".join(summary),
            *contents,
        ]
    ) + "\n"
    return files


def export(database: Path, source: Path, output: Path) -> dict[str, str]:
    """Write all files and remove the pages that left the database."""
    if output.exists() and any(output.iterdir()) and not (output / OVERVIEW).is_file():
        raise ValueError(f"Refusing to overwrite a folder made by something else: {output}")
    files = render_all(database, source)
    for name, text in files.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    for path in output.rglob("*.md"):
        if path.relative_to(output).as_posix() not in files:
            path.unlink()
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=BUNDLED_DATABASE)
    parser.add_argument(
        "--source", type=Path, default=RAW_DIR, help="Snapshot the database was built from"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=READABLE_DIR,
        help="Use a sibling of wiki/raw/, or the links to the original pages break",
    )
    args = parser.parse_args()
    files = export(args.database, args.source, args.output)
    print(f"{len(files)} files in {args.output}")


if __name__ == "__main__":
    main()
