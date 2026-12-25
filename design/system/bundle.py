"""把展示页、四个页面的静态稿、插件面板和朝露公馆说明书各打包成一个 HTML。

源文件分开放（样式表、脚本、示例数据各是各的），页面用相对路径引用它们。有些预览器
（比如桌面应用里的文件预览）不加载外部脚本，所以另外生成全部内嵌的单文件，在哪里都能打开：

    design/system/index.html  ->  design/design-system.html    设计系统展示页
    design/pages/index.html   ->  design/starboard-pages.html  四个页面的静态稿，带编的示例数据
    design/pages/index.html   ->  views/starboard/index.html   AstrBot 里的星空板面板，读真实后端
    extensions/library/guide/index.html  ->  extensions/library/guide.html  朝露公馆说明书，只有 RP 版有

静态稿和面板是同一份页面，只差一个脚本：静态稿带 demo-data.js，面板带 live.js。
面板那一份会跟着插件发布，所以改了 design/ 里的东西要重新生成，测试会检查它是不是最新的。

官网不在这里生成。它的成品不进仓库，由 tools/site_build.py 生成到 _site/，
那边用的也是这里的 bundle()，多出来的三个参数（fill、links、text）就是给它留的。

用法：python design/system/bundle.py          重新生成
      python design/system/bundle.py --check  只检查生成的文件是不是最新的，不写文件
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

DESIGN = Path(__file__).resolve().parent.parent
MANOR = DESIGN.parent / "extensions" / "library"
PAGES = {
    DESIGN / "system" / "index.html": DESIGN / "design-system.html",
    DESIGN / "pages" / "index.html": DESIGN / "starboard-pages.html",
    MANOR / "guide" / "index.html": MANOR / "guide.html",
}
# 插件面板：和静态稿是同一份页面，把示例数据换成接后端的那一层
VIEW = DESIGN.parent / "views" / "starboard" / "index.html"
VIEW_SWAP = {"demo-data.js": "live.js"}
NOTE = "<!-- 这个文件由 design/system/bundle.py 生成，不要手改。要改请改 {src} 引用的源文件，再重新生成。 -->"


def _read(page: Path, ref: str) -> str:
    path = (page.parent / ref).resolve()
    # 只内嵌 design/ 里面的文件，和页面自己旁边的
    if DESIGN not in path.parents and path.parent != page.parent:
        raise SystemExit(f"{page.name} 引用了 design/ 以外的文件：{ref}")
    text = path.read_text(encoding="utf-8").strip()
    # 内嵌以后，前两个结束标签会把代码从中间截断。第三个是给 AstrBot 留的：
    # 它把桥接脚本插在页面里第一个 </body> 前面，要是那个 </body> 在我们的代码里，整页就坏了
    if re.search(r"</(script|style|body)", text, re.IGNORECASE):
        raise SystemExit(
            f"{path.name} 里出现了 </script、</style 或 </body（多半在注释里），内嵌会出错，请先改掉"
        )
    return text


def bundle(
    page: Path,
    swap: dict[str, str] | None = None,
    fill: dict[str, str] | None = None,
    links: tuple[str, ...] = (),
    text: str | None = None,
) -> str:
    """swap：把哪个脚本换成哪个。fill：页面里的 {{名字}} 各填什么。links：哪几种 <link> 可以原样留着。
    text：页面的内容，不给就读 page。要先往页面里添几行再打包的时候用，引用的文件仍然从 page 的位置找。"""
    html = page.read_text(encoding="utf-8") if text is None else text
    for name, value in (fill or {}).items():
        html = html.replace("{{" + name + "}}", value)
    blank = re.findall(r"\{\{\w+\}\}", html)
    if blank:
        raise SystemExit(f"{page.name} 里有没填上的空：{sorted(set(blank))}")
    for old, new in (swap or {}).items():
        tag = f'<script src="{old}"></script>'
        if html.count(tag) != 1:
            raise SystemExit(f"{page.name} 里应该正好有一处 {tag}")
        html = html.replace(tag, f'<script src="{new}"></script>')
    html = re.sub(
        r'<link rel="stylesheet" href="([\w./-]+)">',
        lambda found: f"<style>\n{_read(page, found[1])}\n</style>",
        html,
    )
    html = re.sub(
        r'<script src="([\w./-]+)"></script>',
        lambda found: f"<script>\n{_read(page, found[1])}\n</script>",
        html,
    )
    def kept(tag: str) -> bool:
        rel = re.search(r'\brel="([\w-]+)"', tag)
        return tag.startswith("<link") and bool(rel) and rel[1] in links

    left = [tag for tag in re.findall(r'<(?:link|script)\b[^>]*\b(?:href|src)="[^"#][^>]*>', html) if not kept(tag)]
    if left:
        raise SystemExit(f"{page} 里还有没内嵌的引用：{left}")
    if len(re.findall(r"</body", html, re.IGNORECASE)) != 1:
        raise SystemExit(f"{page} 打包后应该正好有一个 </body>")
    note = NOTE.format(src=page.relative_to(DESIGN.parent).as_posix())
    return html.replace("<!DOCTYPE html>", f"<!DOCTYPE html>\n{note}", 1)


def outputs() -> dict[Path, str]:
    """每个要生成的文件，和它现在应该有的内容。"""
    out = {target: bundle(source) for source, target in PAGES.items()}
    out[VIEW] = bundle(DESIGN / "pages" / "index.html", VIEW_SWAP)
    return out


def stale() -> list[Path]:
    """哪些生成的文件和源文件对不上（不存在也算）。换行符不算差别。"""
    return [
        path
        for path, text in outputs().items()
        if not path.is_file() or path.read_text(encoding="utf-8").replace("\r\n", "\n") != text
    ]


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        old = stale()
        for path in old:
            print(f"不是最新的：{path}")
        raise SystemExit(1 if old else 0)
    for out, text in outputs().items():
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"已生成 {out}（{out.stat().st_size:,} 字节）")
