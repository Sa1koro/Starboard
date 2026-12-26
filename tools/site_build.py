"""把官网生成到 _site/。

这个文件夹不进仓库。发布时由 GitHub Actions 现场生成再交给 GitHub Pages（.github/workflows/pages.yml），
本地想看也是跑这一个脚本。

    python tools/site_build.py              生成到 _site/
    python tools/site_build.py 别的文件夹    生成到别处
    python tools/site_build.py --guide 说明书.html    连同朝露公馆的说明书一起生成

生成的东西：

    index.html     首页。源文件 design/site/index.html，样式和脚本并进去
    atlas.html     星图试用页。面板那四页原样搬来（design/pages/index.html），星图读真的设定库，
                   查询在浏览器里做（design/site/lore.js）；另外三页用编的示例数据（design/pages/demo-data.js）
    lore-data.js   设定库的数据，从 data/strinova_lore.sqlite3 导出，打开星图时才取
    assets/        两个页面用到的图，从 docs/assets/ 复制。没用到的不带
    dew/           朝露公馆的说明书，给了 --guide 才有。首页不写它在哪，暗门在 design/site/dew.js。
                   说明书的成品是 rp 分支的 extensions/library/guide.html，发布时由工作流取来

首页直接双击 _site/index.html 就能看。想照线上的样子看（带地址、带缓存），在仓库根目录运行
python -m http.server -d _site，再打开它印出来的地址。

版本号读 metadata.yaml，官网地址是下面的 SITE_URL。只用标准库。
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "design"
OUT = ROOT / "_site"
HOME = DESIGN / "site" / "index.html"
PANEL = DESIGN / "pages" / "index.html"
BAR = DESIGN / "site" / "atlas-bar.html"
DEW_BAR = DESIGN / "site" / "dew-bar.html"
DEW = "dew/index.html"  # 说明书放在哪，要和 dew.js 里的 DOOR 是同一个文件夹
LORE_DB = ROOT / "data" / "strinova_lore.sqlite3"
# 官网挂在哪。分享卡片的图要写完整地址，所以换了地方（比如挂上自己的域名）要改这一行
SITE_URL = "https://sa1koro.github.io/Starboard/"
# 源文件里的图写成从 design/site/ 往上找 docs/assets/，这样直接打开源文件也看得到；生成时换成成品旁边的 assets/
ASSETS = ("../../docs/assets/", "assets/")
LINKS = ("icon", "apple-touch-icon", "canonical")  # 这几种 <link> 不是要并进页面的东西，留着
# 设定库不适用 AGPL。数据文件要带着署名和许可走，原话见 NOTICE.md
NOTICE = (
    "卡拉彼丘设定库。改编自卡拉彼丘 WIKI（https://wiki.biligame.com/klbq/），署名：卡拉彼丘 WIKI 的编辑者。"
    "许可：CC BY-NC-SA 4.0（https://creativecommons.org/licenses/by-nc-sa/4.0/），不得用于商业用途，改编后须使用同一许可。"
    "改动：转为 Markdown，去掉图片、导航和更新历史，表格改写成文字，切块；其中的星绘笔记由本项目依据上述资料补写。"
    "由 tools/site_build.py 从 data/strinova_lore.sqlite3 导出，不要手改。"
)
# 试用页：往面板的页面里添这几处，别的原样。左边是页面里原有的一行，右边是换成什么
TRIAL = (
    (
        "<title>星空板</title>",
        "<title>星图 · 星空板试用</title>\n"
        '<meta name="description" content="《卡拉彼丘》设定库「星图」的试用页：{{chunks}} 段设定、别名表和「试一句话」，都在浏览器里查。">\n'
        '<link rel="canonical" href="{{site}}atlas.html">\n'
        '<link rel="icon" type="image/svg+xml" href="assets/brand/icon.svg">\n'
        '<link rel="icon" type="image/png" sizes="32x32" href="assets/brand/favicon.png">',
    ),
    ('<link rel="stylesheet" href="pages.css">', '<link rel="stylesheet" href="pages.css">\n<link rel="stylesheet" href="../site/atlas.css">'),
    ("<body>", '<body class="st-trial">'),
    ('<div class="sb-app" id="app">', '{bar}\n<div class="sb-app" id="app">'),
    (
        '<script src="demo-data.js"></script>',
        '<script src="demo-data.js"></script>\n<script src="../site/lore.js"></script>\n<script src="../site/atlas.js"></script>',
    ),
    ("</div>\n\n<script", "</div>\n{foot}\n\n<script"),
)

sys.path.insert(0, str(ROOT))


def bundler():
    """design/system/bundle.py：把页面连同它的样式和脚本合成一个文件。"""
    spec = importlib.util.spec_from_file_location("starboard_bundle", DESIGN / "system" / "bundle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def version() -> str:
    """插件现在的版本号，读 metadata.yaml 里的那一行。"""
    found = re.search(r"^version:\s*(\S+)\s*$", (ROOT / "metadata.yaml").read_text(encoding="utf-8"), re.MULTILINE)
    if not found:
        raise SystemExit("metadata.yaml 里没找到 version")
    return found[1]


def _add(html: str, name: str, *pairs: tuple[str, str]) -> str:
    """把页面里的一行换成另一行。那一行必须正好有一处：页面改过了，这里会停下来，不会悄悄漏掉。"""
    for old, new in pairs:
        if html.count(old) != 1:
            raise SystemExit(f"{name} 里应该正好有一处 {old!r}")
        html = html.replace(old, new)
    return html


def _door(html: str, name: str, folder: str = "") -> str:
    """往页面里添去朝露公馆的暗门。folder 是从这个页面的源文件怎么走到 design/site/。"""
    return _add(
        html,
        name,
        ("</head>", f'<link rel="stylesheet" href="{folder}dew.css">\n</head>'),
        ("</body>", f'<script src="{folder}dew.js"></script>\n</body>'),
    )


def _local(html: str, name: str) -> str:
    """图改成从成品旁边找。换完以后不该再有往上走的路径：那说明用了 docs/assets/ 以外的文件，发布出去就找不到了。"""
    html = html.replace(*ASSETS)
    left = re.findall(r'(?:\b(?:href|src|srcset|data-src)="|url\(["\']?)\.\.?/[^"\')]*', html)
    if left:
        raise SystemExit(f"{name} 里有 docs/assets/ 以外的相对路径：{left}")
    return html


def slim(html: str) -> str:
    """成品里的样式和脚本去掉注释和缩进，访客少下载两成。想看注释的看源文件。

    脚本只删独占整行的注释。跟在代码后面的留着：要删它们，得先分清哪里是字符串、哪里是正则。"""

    def style(found: re.Match) -> str:
        return found[1] + re.sub(r"\n\s+", "\n", re.sub(r"/\*.*?\*/", "", found[2], flags=re.S)) + found[3]

    def script(found: re.Match) -> str:
        text = re.sub(r"^[ \t]*/\*(?:(?!\*/).)*\*/[ \t]*\n", "", found[2], flags=re.S | re.M)
        text = re.sub(r"^[ \t]*//.*\n", "", text, flags=re.M)
        return found[1] + re.sub(r"^[ \t]+", "", text, flags=re.M) + found[3]

    html = re.sub(r"(<style>)(.*?)(</style>)", style, html, flags=re.S)
    return re.sub(r"(<script>)(.*?)(</script>)", script, html, flags=re.S)


def home(stats: dict, door: bool = False) -> str:
    """首页：样式和脚本并进去，版本号、官网地址和设定库的两个数填上。stats 是 lore_stats() 给的总数。"""
    html = HOME.read_text(encoding="utf-8")
    if door:
        html = _door(html, HOME.name)
    fill = {"version": version(), "site": SITE_URL, "chunks": f"{stats['chunks']:,}", "notes": str(stats["notes"])}
    return slim(_local(bundler().bundle(HOME, text=html, fill=fill, links=LINKS), HOME.name))


def lore_data() -> dict:
    """设定库，和查它要用的东西，给浏览器里的 lore.js。

    别名的先后、哪些词算线索、哪些条目是角色，都直接取 Python 那边算好的，不让 lore.js 再算一遍：
    次序差一点，排出来的片段就可能不一样。"""
    from xiaohui import lore_db
    from xiaohui.panel import NOTES

    library = lore_db.StrinovaLoreDB(LORE_DB)
    if not library.chunk_count:
        raise SystemExit(f"设定库没读到：{LORE_DB}")
    conf = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    with library._connect() as db:
        chunks = [list(row) for row in db.execute("SELECT id, title, category, section, priority, content FROM lore_chunks ORDER BY id")]
        aliases = [list(row) for row in db.execute("SELECT alias, target_title, strong FROM entity_aliases ORDER BY rowid")]
        # 和 xiaohui/panel.py 列条目用的是同一句，先后也就一样
        pages = [
            list(row)
            for row in db.execute(
                "SELECT title, category, COUNT(*) AS chunks FROM lore_chunks GROUP BY title, category ORDER BY chunks DESC, title"
            )
        ]
    if any(not alias or strong not in (0, 1) for alias, _, strong in aliases):
        raise SystemExit("别名表里有空的别名，或者强弱不是 0 和 1，lore.js 没照这种情况写")
    return {
        "version": version(),
        "notes": NOTES,
        # 试用页没有人改设置，照默认的来：回答前预先带设定，最多几段、多少字；她自己去翻时最多多少字
        "limits": {
            "ahead": bool(conf["enable_lore_pre_inject"]["default"]),
            "top": max(1, int(conf["lore_top_k"]["default"])),
            "chars": max(0, int(conf["lore_inject_max_chars"]["default"])),
            "search": max(0, int(conf["lore_search_max_chars"]["default"])),
        },
        "cues": {
            "self_names": sorted(lore_db.SELF_NAMES),
            "skill": list(lore_db.SKILL_CUES),
            "skill_kinds": [[kind, list(words)] for kind, words in lore_db.SKILL_KINDS.items()],
            "self_lore": list(lore_db.SELF_LORE_CUES),
            "game": list(lore_db.GAME_CONTEXT_CUES),
            "player_category": lore_db.PLAYER_CATEGORY,
            "player_pages": sorted(library._player_pages),
            "alias_noise": lore_db.ALIAS_NOISE.pattern,
            "awakening_short": lore_db.AWAKENING_SHORT.pattern,
            "role_questions": list(lore_db.ROLE_QUESTIONS),
            "story_categories": list(lore_db.STORY_CATEGORIES),
            "story": list(lore_db.STORY_CUES),
            "inpatient": list(lore_db.INPATIENT_CUES),
            "care": list(lore_db.CARE_TERMS),
            "share": lore_db.RELEVANT_SHARE,
        },
        "strong": [[alias, targets] for alias, targets in library.strong_aliases.items()],
        "weak": [[alias, targets] for alias, targets in library.contextual_aliases.items()],
        "characters": sorted(library._characters),
        "skills": sorted(library._skill_names),
        "seasons": {str(number): title for number, title in library._seasons.items()},
        "episodes": {str(chunk): sorted(numbers) for chunk, numbers in library._episodes.items() if numbers},
        "pages": pages,
        "aliases": aliases,
        "chunks": chunks,
    }


def lore_stats(data: dict) -> dict:
    """设定库的五个总数，和面板首页拿到的一样（xiaohui/panel.py 的 _overview）。"""
    return {
        "titles": len(data["pages"]),
        "chunks": len(data["chunks"]),
        "aliases": len(data["aliases"]),
        "strong": sum(1 for _, _, strong in data["aliases"] if strong),
        "notes": sum(1 for _, category, _ in data["pages"] if category == data["notes"]),
    }


def lore_script(data: dict) -> str:
    """数据写成一个脚本文件。这样试用页用一个 <script> 就能取到，直接双击打开 atlas.html 也行。"""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    # 这两个字在 JSON 里合法，在老一点的浏览器的脚本里算换行
    text = text.replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    return f"/* {NOTICE} */\nwindow.StarboardLoreData={text};\n"


def atlas(data: dict, script: str, door: bool = False) -> str:
    """星图试用页：面板的页面，添上一条说明、一行出处，和接到浏览器里那份设定库的一层。"""
    html = PANEL.read_text(encoding="utf-8")
    bar, _, foot = BAR.read_text(encoding="utf-8").partition("<!-- 以下放在页面最下面 -->")
    if not foot:
        raise SystemExit(f"{BAR.name} 里要有一行「<!-- 以下放在页面最下面 -->」，把上下两段分开")
    bar = re.sub(r"<!--.*?-->", "", bar, flags=re.S)  # 这个文件开头的说明不带进成品
    fresh = [(old, new.replace("{bar}", bar.strip()).replace("{foot}", foot.strip())) for old, new in TRIAL]
    html = _add(html, PANEL.name, *fresh)
    if door:
        html = _door(html, PANEL.name, "../site/")
    stats = lore_stats(data)
    fill = {
        "site": SITE_URL,
        "version": data["version"],
        "chunks": f"{stats['chunks']:,}",
        "notes": str(stats["notes"]),
        "stats": json.dumps(stats, separators=(",", ":")),
        # 数据换了，地址也跟着换，访客不会拿着旧的数据配新的页面
        "stamp": hashlib.sha256(script.encode("utf-8")).hexdigest()[:10],
    }
    return slim(_local(bundler().bundle(PANEL, text=html, fill=fill, links=LINKS), "atlas.html"))


def read_guide(path: Path | None) -> str:
    """朝露公馆说明书的成品。没给、没有这个文件或者是空的（发布时没取到），都当没有。"""
    text = path.read_text(encoding="utf-8").strip() if path and path.is_file() else ""
    if path and not text:
        print(f"没拿到说明书（{path}），这次的官网不带朝露公馆")
    return text


def dew(guide: str) -> str:
    """朝露公馆的说明书。正文是 rp 分支打好的成品，原样用；这里只在最上面添一条，写明这是哪、怎么装、怎么回官网。"""
    bar = re.sub(r"<!--.*?-->", "", DEW_BAR.read_text(encoding="utf-8"), flags=re.S)
    icons = (
        '<link rel="icon" type="image/svg+xml" href="../assets/brand/icon.svg">\n'
        '<link rel="icon" type="image/png" sizes="32x32" href="../assets/brand/favicon.png">\n'
    )
    return slim(_add(guide, "说明书", ("</head>", f"{icons}</head>"), ("<body>", f"<body>\n{bar.strip()}")))


def pictures(*pages: str) -> list[str]:
    """页面用到的图和图标：成品里所有指向 assets/ 的地址，加上分享卡片那张。"""
    found = set()
    for html in pages:
        found.update(re.findall(r'\b(?:href|src|srcset|data-src)="(assets/[^"#?]+)"', html))
        found.update(url[len(SITE_URL):] for url in re.findall(r'<meta property="og:image" content="([^"]+)"', html))
    return sorted(found)


def site(guide: str = "") -> dict[str, str]:
    """要写出去的文件：名字，和它的内容。guide 是朝露公馆说明书的成品，没给就没有这一页，也没有去那里的暗门。"""
    data = lore_data()
    script = lore_script(data)
    door = bool(guide)
    files = {"index.html": home(lore_stats(data), door), "atlas.html": atlas(data, script, door), "lore-data.js": script}
    if door:
        files[DEW] = dew(guide)
    return files


def build(out: Path = OUT, guide: str = "") -> dict[str, int]:
    """生成整个官网。返回每个文件有多大，图一并算上。"""
    out = Path(out).resolve()
    if out == ROOT or ROOT.is_relative_to(out):
        raise SystemExit(f"不能生成到 {out}：会把仓库清掉")
    files = site(guide)
    if out.exists():
        shutil.rmtree(out)  # 上回留下的全清掉，免得改了名的旧文件还跟着发布出去
    out.mkdir(parents=True)
    sizes = {}
    for name, text in files.items():
        (out / name).parent.mkdir(exist_ok=True)
        (out / name).write_text(text, encoding="utf-8", newline="\n")
        sizes[name] = (out / name).stat().st_size
    for name in pictures(files["index.html"], files["atlas.html"]):
        source = ROOT / "docs" / name
        if not source.is_file():
            raise SystemExit(f"页面用了一张不存在的图：docs/{name}")
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, out / name)
        sizes[name] = source.stat().st_size
    return sizes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="把官网生成到一个文件夹里")
    parser.add_argument("target", nargs="?", type=Path, default=OUT, help="生成到哪，默认 _site/")
    parser.add_argument("--guide", type=Path, help="朝露公馆说明书的成品。没有这个文件或者是空的，就当没给")
    args = parser.parse_args()
    made = build(args.target, read_guide(args.guide))
    for name, size in made.items():
        if not name.startswith("assets/"):
            print(f"已生成 {args.target / name}（{size:,} 字节）")
    art = [size for name, size in made.items() if name.startswith("assets/")]
    print(f"图 {len(art)} 张，共 {sum(art):,} 字节")
