"""The site: two pages and a data file, built into _site/ by tools/site_build.py and published by
.github/workflows/pages.yml. The built folder is not kept in the repository, so these tests build it
themselves, into a temporary folder.

Here: what the built pages point at, what they say about their pictures and about the lore library, what
must not get into them, that the README sends people to the address the site is built for, that the hidden
page is there only together with the ways to it, and that the workflow checks the site before it publishes it.
That the star atlas answers the same in the browser as in the plugin is tests/test_site_lore.py."""

import gzip
import hashlib
import importlib.util
import io
import json
import re
import shutil
import sqlite3
import struct
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "design" / "site" / "index.html"
PANEL = ROOT / "design" / "pages" / "index.html"
WORKFLOW = ROOT / ".github" / "workflows" / "pages.yml"
REPO = "https://github.com/Sa1koro/Starboard"
LATEST = REPO + "/releases/latest"
WIKI = "https://wiki.biligame.com/klbq/"
LICENCE = "https://creativecommons.org/licenses/by-nc-sa/4.0/"
PAGES = ("index.html", "atlas.html")
REFERENCES = ("src", "srcset", "data-src", "data-lore", "href")


def builder():
    spec = importlib.util.spec_from_file_location("starboard_site_build", ROOT / "tools" / "site_build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read(path: Path) -> str:
    return path.read_text(encoding="utf8")


class Tags(HTMLParser):
    """Every start tag of a page with its attributes, the text inside the footer quote,
    and each framed picture link with the pictures inside it."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []
        self.frames: list[tuple[dict, list[dict]]] = []
        self.quote = ""
        self._in_quote = False
        self._frame = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag == "blockquote":
            self._in_quote = True
        elif tag == "cite":
            self._in_quote = False
        elif tag == "a" and "st-frame" in (attrs.get("class") or "").split():
            self._frame = (attrs, [])
            self.frames.append(self._frame)
        elif tag == "img" and self._frame:
            self._frame[1].append(attrs)

    def handle_endtag(self, tag):
        if tag == "blockquote":
            self._in_quote = False
        elif tag == "a":
            self._frame = None

    def handle_data(self, data):
        if self._in_quote:
            self.quote += data

    def of(self, name: str) -> list[dict]:
        return [attrs for tag, attrs in self.tags if tag == name]


def pixels(path: Path) -> tuple[int, int]:
    head = path.read_bytes()[:32]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return struct.unpack(">II", head[16:24])
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return struct.unpack("<HH", head[6:10])
    raise AssertionError(f"not a PNG or GIF: {path.name}")


def anchor(heading: str) -> str:
    """The id GitHub gives a Markdown heading: lower case, punctuation dropped, spaces to hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = builder()
        folder = Path(tempfile.mkdtemp(prefix="starboard-site-"))
        cls.addClassCleanup(shutil.rmtree, folder, ignore_errors=True)
        cls.out = folder / "site"
        cls.sizes = cls.site.build(cls.out)
        cls.html = {name: read(cls.out / name) for name in PAGES}
        cls.page = {name: Tags(html) for name, html in cls.html.items()}
        # A page's own markup, without the style sheets and scripts that were put into it.
        cls.markup = {name: re.sub(r"<(script|style)>.*?</\1>", "", html, flags=re.S) for name, html in cls.html.items()}
        cls.scripts = {name: re.findall(r"<script>\n(.*?)\n</script>", html, re.S) for name, html in cls.html.items()}
        cls.local = {}  # page -> (attribute, value) of every reference to a file next to it
        for name, page in cls.page.items():
            cls.local[name] = [
                (f"{tag} {attr}", attrs[attr])
                for tag, attrs in page.tags
                for attr in REFERENCES
                if attrs.get(attr) and not re.match(r"[a-z]+:|#", attrs[attr])
            ]
        # The tabs of the star atlas that a link may ask for by name: the trial page's own list.
        cls.tabs = re.search(r"tab=\(([\w|]+)\)", read(HOME.parent / "atlas.js"))[1].split("|")
        # The library's own counts, asked of the file itself and not of the code under test.
        with closing(sqlite3.connect(cls.site.LORE_DB)) as db:
            cls.chunks = db.execute("SELECT COUNT(*) FROM lore_chunks").fetchone()[0]
            # Her own notes are filed under this category; the panel shows it by a shorter name.
            cls.notes = db.execute("SELECT COUNT(DISTINCT title) FROM lore_chunks WHERE category = '星绘诊疗笔记(主观记忆)'").fetchone()[0]

    def test_site_is_built_and_not_kept(self):
        self.assertEqual(self.site.OUT, ROOT / "_site")
        self.assertIn("/_site/", read(ROOT / ".gitignore").split())
        # The page used to be kept in docs/, a folder GitHub Pages can serve as it is.
        for old in ("index.html", ".nojekyll"):
            self.assertFalse((ROOT / "docs" / old).exists(), f"docs/{old} is from before the site was built by the workflow")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["assets", "atlas.html", "index.html", "lore-data.js"])
        # Built again, the same comes out: nothing in it depends on the clock or on the machine.
        for name, text in self.site.site().items():
            self.assertEqual(text, read(self.out / name), name)

    def test_version_and_address_are_filled_in_from_one_place(self):
        version = self.site.version()
        self.assertRegex(version, r"^v\d+\.\d+\.\d+$")
        for source in (HOME, self.site.BAR):
            self.assertIsNone(re.search(r"v\d+\.\d+\.\d+", read(source)), f"write {{{{version}}}} in {source.name}")
        for piece in (f"当前版本 <b>{version}</b>", f"astrbot_plugin_xiaohui_core-{version}.zip", f"星绘弦序列 · {version}"):
            self.assertIn(piece, self.markup["index.html"])
        self.assertIn(f"插件 {version} 随包的那一份", self.markup["atlas.html"])
        for name in PAGES:
            self.assertIsNone(re.search(r"\{\{\w+\}\}", self.markup[name]), name)
        site = self.site.SITE_URL
        self.assertTrue(site.startswith("https://") and site.endswith("/"))
        canonical = {name: [link["href"] for link in self.page[name].of("link") if link.get("rel") == "canonical"] for name in PAGES}
        self.assertEqual(canonical, {"index.html": [site], "atlas.html": [site + "atlas.html"]})
        metas = {m.get("property"): m.get("content") for m in self.page["index.html"].of("meta") if m.get("property")}
        self.assertEqual(metas["og:url"], site)
        self.assertTrue(metas["og:image"].startswith(site))
        card = self.out / metas["og:image"][len(site):]
        self.assertEqual(pixels(card), (int(metas["og:image:width"]), int(metas["og:image:height"])))

    def test_numbers_about_the_library_are_counted_from_it(self):
        chunks, notes = f"{self.chunks:,}", str(self.notes)
        self.assertGreater(self.chunks, 2000)
        self.assertGreater(self.notes, 20)
        for source in (HOME, self.site.BAR):
            self.assertNotIn(chunks, read(source), f"write {{{{chunks}}}} in {source.name}")
        home = self.markup["index.html"]
        for piece in (
            f"{chunks} 段设定",
            f"离线的库，{chunks} 段，其中 {notes} 条是星绘第一人称的笔记",
            f"data-digits>{chunks}</span>",
            f"data-digits>{notes}</span>",
            f"<mark>卡丘设定 {chunks} 条</mark>",
        ):
            self.assertIn(piece, home)
        trial = self.markup["atlas.html"]
        self.assertIn(f"真的设定库，{chunks} 段", trial)
        self.assertIn(f"其中 {notes} 条星绘笔记", trial)

    def test_nothing_is_loaded_from_another_site(self):
        for name in PAGES:
            page = self.page[name]
            with self.subTest(name):
                self.assertFalse([s for s in page.of("script") if s.get("src")])
                self.assertFalse([tag for tag, _ in page.tags if tag in ("iframe", "object", "embed")])
                self.assertFalse([f for f in page.of("form") if f.get("action")], "a form here is filled in and answered on the page")
                for link in page.of("link"):
                    self.assertIn(link.get("rel"), self.site.LINKS)
                for tag, attrs in page.tags:
                    for attr in REFERENCES[:-1]:
                        self.assertNotRegex(attrs.get(attr) or "", r"^(?:[a-z]+:)?//", f"{tag} {attr}")
                # Style sheets carry their pictures inside them. A drawing may point at a part of itself (#, or %23 once it is packed).
                self.assertIsNone(re.search(r"@import|url\((?![\"']?(?:data:|#|%23))", self.html[name]))
                # Only links and the library's address may name a file that is not a picture.
                for attr, value in self.local[name]:
                    if attr not in ("a href", "aside data-lore"):
                        self.assertTrue(value.startswith("assets/"), f"{attr}={value}")
        self.assertFalse(self.page["index.html"].of("form"))

    def test_every_file_the_pages_point_at_is_there(self):
        self.assertGreater(len(self.local["index.html"]), 12)
        used = set()
        for name in PAGES:
            for attr, value in self.local[name]:
                file = unquote(re.split(r"[?#]", value)[0])
                used.add(file)
                with self.subTest(page=name, value=value):
                    path = self.out / file
                    self.assertTrue(path.is_file(), attr)
                    # GitHub Pages tells upper case from lower case; this disk may not.
                    self.assertIn(path.name, [p.name for p in path.parent.iterdir()])
        # And nothing is sent along that no page uses. The card for link previews is named by its full address.
        card = next(m["content"] for m in self.page["index.html"].of("meta") if m.get("property") == "og:image")
        used.add(card[len(self.site.SITE_URL):])
        shipped = {p.relative_to(self.out).as_posix() for p in self.out.rglob("*") if p.is_file()}
        self.assertEqual(shipped, used | {"lore-data.js", *PAGES})

    def test_pictures_say_what_they_show_and_keep_their_shape(self):
        page = self.page["index.html"]
        images = page.of("img")
        self.assertGreaterEqual(len(images), 6)
        for img in images:
            with self.subTest(img.get("src")):
                self.assertGreaterEqual(len(img.get("alt") or ""), 12, "say what is in the picture")
                self.assertEqual((int(img["width"]), int(img["height"])), pixels(self.out / img["src"]))
        # A still shown in place of an animation fills the same box.
        stills = [s["srcset"] for s in page.of("source")]
        self.assertEqual(stills, ["assets/panel/route-replay.png"])
        self.assertEqual(pixels(self.out / stills[0]), pixels(self.out / "assets/panel/route-replay.gif"))
        looks = [b for b in page.of("button") if b.get("data-src")]
        self.assertEqual(len(looks), 3)
        for button in looks:
            self.assertGreaterEqual(len(button.get("data-alt") or ""), 12)
        self.assertEqual(looks[0]["data-src"], next(i["src"] for i in images if i.get("id") == "st-shot"))

    def test_framed_pictures_open_in_the_page(self):
        page = self.page["index.html"]
        framed = [attrs for _, attrs in page.tags if "st-frame" in (attrs.get("class") or "").split()]
        self.assertGreaterEqual(len(framed), 6)
        self.assertEqual(len(framed), len(page.frames), "a frame that is not a link cannot be enlarged")
        for link, images in page.frames:
            with self.subTest(link.get("href")):
                self.assertEqual(len(images), 1)
                # Enlarged, it is the file the small picture already shows: nothing more to fetch,
                # and with scripts off the link still opens that picture.
                self.assertEqual(link["href"], images[0]["src"])
        # The script builds the enlarged layer, the style sheet dresses it: they must use the same names.
        script, sheet = read(HOME.parent / "site.js"), read(HOME.parent / "site.css")
        built = set(re.findall(r'"(st-zoom[\w-]*)"', script))
        self.assertGreaterEqual(len(built), 5)
        self.assertEqual(built, set(re.findall(r"\.(st-zoom[\w-]*)", sheet)))
        states = set(re.findall(r'box\.classList\.\w+\("(is-[\w-]+)"', script))
        self.assertEqual(states, {"is-open", "is-zoomed", "is-held"})
        for state in states:
            self.assertRegex(sheet, rf"\.st-zoom(?:\.is-[\w-]+)*\.{state}\b")

    def test_home_page_leads_to_the_trial_and_back(self):
        links = [a.get("href") or "" for a in self.page["index.html"].of("a")]
        self.assertIn("atlas.html", links)
        deep = [href for href in links if href.startswith("atlas.html?")]
        self.assertTrue(deep)
        # A link may ask for a tab of the star atlas by name; the trial page must know the name, and the panel must have the tab.
        for href in deep:
            self.assertIn(re.fullmatch(r"atlas\.html\?tab=(\w+)", href)[1], self.tabs)
        tabs = re.search(r'data-tabs="atlas">(.*?)</div>', read(PANEL), re.S)[1]
        for name in self.tabs:
            self.assertIn(f'data-tab="{name}"', tabs)
        self.assertIn("index.html", [a.get("href") for a in self.page["atlas.html"].of("a")])

    def test_readme_sends_people_to_the_site(self):
        site = self.site.SITE_URL
        host = urlsplit(site).netloc
        readme = read(ROOT / "README.md")

        def addresses(text):
            # Links to the site's own host, and to any GitHub Pages host: an old or misspelt address must not slip by.
            hosts = [(href, urlsplit(href).netloc) for href in re.findall(r"https://[^\s)\"'<>]+", text)]
            return [href for href, at in hosts if at == host or at.endswith(".github.io")]

        # On the first screen, above the first section.
        self.assertIn(site, addresses(readme.split("\n## ")[0]))
        for href in addresses(readme):
            with self.subTest(href):
                # One address, the one the pages are built for, and only pages that the build makes.
                self.assertTrue(href.startswith(site), f"the site is at {site}")
                page = urlsplit(href[len(site):])
                self.assertIn(page.path or "index.html", PAGES)
                if page.query:
                    self.assertEqual(page.path, "atlas.html")
                    self.assertIn(page.query, [f"tab={name}" for name in self.tabs])

    def test_the_package_is_fetched_from_the_newest_release(self):
        # The address names no version: between a merge and its release, one that did would lead nowhere.
        step = re.search(r'<ol class="st-steps">(.*?)</li>', self.markup["index.html"], re.S)[1]
        self.assertIn(f'href="{LATEST}"', step)
        for name in ("README.md", "docs/usage.md"):
            step = re.search(r"^1\. .*$", read(ROOT / name), re.M)[0]
            self.assertIn(f"({LATEST})", step, name)
            self.assertIn("「从文件安装」", read(ROOT / name), name)

    def test_trial_is_the_panel_with_the_real_library_behind_the_star_atlas(self):
        html, markup, page = self.html["atlas.html"], self.markup["atlas.html"], self.page["atlas.html"]
        self.assertEqual([b.get("class") for b in page.of("body")], ["st-trial"])
        self.assertEqual(len(re.findall(r"</body", html)), 1)
        order = [markup.index(piece) for piece in ('<aside class="st-try"', '<div class="sb-app" id="app">', '<footer class="st-try-foot">')]
        self.assertEqual(order, sorted(order))
        self.assertLessEqual({"paper", "lobby", "tablet"}, {b.get("data-set-look") for b in page.of("button")})

        # The made-up data first, then the lookup, then the layer that sends the star atlas to the lookup,
        # and only then the page's own script, which asks for its data as soon as it runs.
        scripts = self.scripts["atlas.html"]
        parts = ("design/pages/demo-data.js", "design/site/lore.js", "design/site/atlas.js", "design/pages/pages.js")
        order = [scripts.index(self.inlined(part)) for part in parts]
        self.assertEqual(order, sorted(order))
        # It has no backend, and it tells nobody what a visitor looked up.
        self.assertNotIn(self.inlined("design/pages/live.js"), scripts)
        for call in ("fetch(", "XMLHttpRequest", "WebSocket", "EventSource", "sendBeacon"):
            self.assertNotIn(call, html)

        # The page names the data file it was built with, and the totals it shows before that file arrives are the library's.
        bar = next(a for a in page.of("aside") if a.get("class") == "st-try")
        data = read(self.out / "lore-data.js")
        self.assertEqual(bar["data-lore"], "lore-data.js?v=" + hashlib.sha256(data.encode("utf8")).hexdigest()[:10])
        stats = json.loads(bar["data-stats"])
        self.assertEqual((stats["chunks"], stats["notes"]), (self.chunks, self.notes))

    def test_trial_says_what_is_real_and_whose_the_library_is(self):
        markup = self.markup["atlas.html"]
        self.assertIn("另外三页是编的示例，群和群友都不存在", markup)
        foot = markup[markup.index('<footer class="st-try-foot">'):]
        for piece in (f'href="{WIKI}"', f'href="{LICENCE}"', "卡拉彼丘 WIKI 的编辑者", "CC BY-NC-SA 4.0", "不得用于商业用途", "和游戏官方没有关系"):
            self.assertIn(piece, foot)
        # NOTICE.md is where those terms are set out.
        notice = read(ROOT / "NOTICE.md")
        for piece in (WIKI, LICENCE, "卡拉彼丘 WIKI 的编辑者"):
            self.assertIn(piece, notice)

    def test_links_into_the_repository_lead_to_real_files_and_headings(self):
        outside = {name: [a["href"] for a in self.page[name].of("a") if re.match(r"[a-z]+:", a.get("href") or "")] for name in PAGES}
        self.assertGreater(len(outside["index.html"]), 15)
        self.assertEqual(sorted(outside["atlas.html"]), sorted([WIKI, LICENCE, REPO]))
        for href in outside["index.html"]:
            if href == LATEST:
                continue
            url = urlsplit(href)
            with self.subTest(href):
                self.assertEqual(url.scheme, "https")
                if url.netloc != "github.com":
                    self.assertEqual(href, WIKI)
                    continue
                self.assertTrue(href.startswith(REPO), "only this repository")
                rest = unquote(url.path[len(urlsplit(REPO).path):])
                if not rest:
                    continue
                self.assertTrue(rest.startswith("/blob/main/"), rest)
                path = ROOT / rest[len("/blob/main/"):]
                self.assertTrue(path.is_file(), rest)
                if url.fragment:
                    heads = re.findall(r"^#+ (.+)$", read(path), re.M)
                    self.assertIn(unquote(url.fragment), [anchor(h) for h in heads])

    def test_tabs_and_in_page_links_land_on_the_sections(self):
        page = self.page["index.html"]
        ids = [attrs["id"] for _, attrs in page.tags if attrs.get("id")]
        self.assertEqual(len(ids), len(set(ids)))
        inside = [a["href"][1:] for a in page.of("a") if (a.get("href") or "").startswith("#")]
        self.assertTrue(set(inside) <= set(ids), set(inside) - set(ids))
        sections = [attrs["id"] for tag, attrs in page.tags if tag == "section" and "st-sec" in (attrs.get("class") or "")]
        tabs = re.search(r'<nav class="sb-nav st-nav[^>]*>(.*?)</nav>', self.markup["index.html"], re.S)[1]
        self.assertEqual(re.findall(r'href="#([\w-]+)"', tabs), sections)

    def test_home_page_wears_the_paper_look_only(self):
        self.assertEqual(self.page["index.html"].of("html")[0].get("data-look"), "paper")
        # No look switch, and no remembered look from the panel on the same address.
        self.assertNotIn("data-set-look", self.markup["index.html"])
        self.assertNotIn("localStorage", read(HOME))
        for other in ("lobby", "tablet"):
            self.assertNotIn(f"[data-look={other}]", self.html["index.html"])

    def test_her_quote_is_hers_and_says_where_it_is_from(self):
        page = self.page["index.html"]
        said = page.quote.strip().strip("“”")
        record = ROOT / "wiki" / "readable" / "角色" / "星绘_档案馆.md"
        sentences = [s for s in re.split(r"(?<=。)", said) if s]
        self.assertEqual(len(sentences), 2)
        for sentence in sentences:
            self.assertIn(sentence, read(record))
        cited = [a["href"] for a in page.of("a") if unquote(a.get("href") or "").endswith(record.relative_to(ROOT).as_posix())]
        self.assertEqual(len(cited), 1)

    def inlined(self, part):
        """A script file the way the site carries it."""
        return re.search(r"<script>\n(.*)\n</script>", self.site.slim(f"<script>\n{read(ROOT / part).strip()}\n</script>"), re.S)[1]

    def test_site_leaves_the_comments_at_home(self):
        part = "/* 开头的说明\n   第二行 */ \nvar a = 1; /* 跟着代码的 */\n  // 一句说明\n  var b = \"// 不是注释\"; // 行尾的\n/* 一行 */ var c = 2;"
        kept = 'var a = 1; /* 跟着代码的 */\nvar b = "// 不是注释"; // 行尾的\n/* 一行 */ var c = 2;'
        self.assertEqual(self.site.slim(f"<script>\n{part}\n</script>"), f"<script>\n{kept}\n</script>")
        self.assertEqual(self.site.slim("<style>\n/* 说明 */\n.a{\n  color:red; /* 红 */\n}\n</style>"), "<style>\n.a{\ncolor:red; \n}\n</style>")
        self.assertEqual(self.site.slim("<p>  // 正文\n  /* 照旧 */</p>"), "<p>  // 正文\n  /* 照旧 */</p>")
        for name, scripts in self.scripts.items():
            self.assertFalse(re.findall(r"^(?:[ \t]|//).*", "\n".join(scripts), re.M), name)

    def test_site_stays_light(self):
        self.assertLess(self.sizes["index.html"], 250 * 1024)
        self.assertLess(self.sizes["atlas.html"], 480 * 1024)
        self.assertLess(sum(size for name, size in self.sizes.items() if name.startswith("assets/")), 2 * 1024 * 1024)
        # The library is fetched once, when the star atlas is opened, and GitHub Pages sends it compressed.
        data = (self.out / "lore-data.js").read_bytes()
        self.assertLess(len(data), 4 * 1024 * 1024)
        self.assertLess(len(gzip.compress(data, 6)), 1400 * 1024)

    def test_no_manual_no_hidden_page_and_no_way_to_it(self):
        for name in PAGES:
            self.assertNotIn("st-dew", self.html[name])
            self.assertNotIn("dew/", self.html[name])

    def test_workflow_checks_the_site_before_it_publishes(self):
        text = read(WORKFLOW)
        steps = [
            text.index(piece)
            for piece in (
                "python design/system/bundle.py --check",
                'python -m unittest discover -s tests -p "test_site*.py"',
                "python tools/site_build.py",
                "actions/upload-pages-artifact@",
                "actions/deploy-pages@",
            )
        ]
        self.assertEqual(steps, sorted(steps), "check, build, hand over, publish, in that order")
        # The hidden page comes from another branch. Without it the rest of the site is still published.
        fetch = text[text.index("朝露公馆"):text.index("python tools/site_build.py")]
        self.assertIn("\n        continue-on-error: true\n", fetch)
        file = re.search(r"git show FETCH_HEAD:extensions/library/guide\.html > (\S+)\n", fetch)[1]
        self.assertIn(f"python tools/site_build.py --guide {file}\n", text)
        self.assertRegex(text, rf"path: {self.site.OUT.name}\n")
        # A pull request gets the checks and the build, and stops there.
        self.assertRegex(text, r"\n  pull_request:")
        publish = text[text.index("\n  deploy:"):]
        self.assertRegex(publish, r"\n    needs: build\n")
        self.assertRegex(publish, r"\n    if: github\.event_name != 'pull_request' && github\.ref == 'refs/heads/main'\n")
        # Only the publishing job may write anything, and only to Pages.
        self.assertRegex(text, r"\npermissions:\n  contents: read\n")
        self.assertEqual(re.findall(r"^\s+([\w-]+): write$", text, re.M), ["pages", "id-token"])
        self.assertLess(text.index("\n  deploy:"), text.index("pages: write"))


class HiddenPage(unittest.TestCase):
    """The manual of the role-play edition, kept on the branch rp and published at dew/. The home page does not say so."""

    GUIDE = (
        '<!DOCTYPE html>\n<html lang="zh-CN" data-look="paper">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="robots" content="noindex, nofollow">\n<title>说明书</title>\n<style>\n/* 说明 */\n.guide{\n  color:red;\n}\n</style>\n</head>\n'
        '<body>\n<div class="sb-app guide"><h1>说明书</h1></div>\n</body>\n</html>\n'
    )

    @classmethod
    def setUpClass(cls):
        cls.site = builder()
        folder = Path(tempfile.mkdtemp(prefix="starboard-dew-"))
        cls.addClassCleanup(shutil.rmtree, folder, ignore_errors=True)
        cls.out = folder / "site"
        cls.sizes = cls.site.build(cls.out, cls.GUIDE)
        cls.html = {name: read(cls.out / name) for name in (*PAGES, cls.site.DEW)}
        cls.page = {name: Tags(html) for name, html in cls.html.items()}

    def test_manual_is_published_as_it_is_under_one_line_about_where_you_are(self):
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["assets", "atlas.html", "dew", "index.html", "lore-data.js"])
        html, page = self.html[self.site.DEW], self.page[self.site.DEW]
        self.assertIn('<div class="sb-app guide"><h1>说明书</h1></div>', html)
        self.assertLess(html.index('<aside class="dew-bar"'), html.index("<h1>"))
        self.assertIn("noindex", next(m["content"] for m in page.of("meta") if m.get("name") == "robots"))
        links = [a["href"] for a in page.of("a")]
        self.assertIn(REPO + "/tree/rp", links)
        folder = (self.out / self.site.DEW).parent
        near = [a["href"] for tag in ("a", "link") for a in page.of(tag) if not re.match(r"[a-z]+:|#", a["href"])]
        self.assertEqual(near, ["../index.html", "../assets/brand/icon.svg", "../assets/brand/favicon.png"])
        for href in near:
            self.assertTrue((folder / href).resolve().is_file(), href)

    def test_ways_in_are_hidden_and_lead_to_the_manual(self):
        script, sheet = read(HOME.parent / "dew.js"), read(HOME.parent / "dew.css")
        self.assertEqual(re.search(r'DOOR = "([\w/]+)"', script)[1] + "index.html", self.site.DEW)
        for name in PAGES:
            with self.subTest(name):
                self.assertIn(f"<script>\n{self.site.slim(f'<script>{chr(10)}{script.strip()}{chr(10)}</script>')[9:-10]}\n</script>", self.html[name])
                # No link to it, and no word of it, until somebody finds the way.
                self.assertFalse([a for a in self.page[name].of("a") if "dew" in (a.get("href") or "")])
                self.assertNotIn("朝露公馆", re.sub(r"<(script|style)>.*?</\1>", "", self.html[name], flags=re.S))
        self.assertLess(self.sizes["index.html"], 250 * 1024)
        self.assertLess(self.sizes["atlas.html"], 480 * 1024)
        # The moon on the home page is one of the ways, the name in a passage of the library is the other.
        self.assertRegex(read(HOME), r'<i class="sb-sticker" data-s="moon"')
        self.assertIn('el("p.pg-text", { text: c.text })', read(PANEL.parent / "pages.js"))
        for cls in ("is-setting", "is-dew", "st-dew"):
            self.assertIn(cls, script)
            self.assertIn(f".{cls}", sheet)
        with closing(sqlite3.connect(self.site.LORE_DB)) as db:
            name = re.search(r'NAME = "(.+?)"', script)[1]
            self.assertGreater(db.execute("SELECT COUNT(*) FROM lore_chunks WHERE content LIKE ?", (f"%{name}%",)).fetchone()[0], 0)

    def test_a_manual_that_was_not_fetched_leaves_the_site_as_it_was(self):
        self.assertEqual(sorted(self.site.site("")), sorted([*PAGES, "lore-data.js"]))
        empty, full = self.out.parent / "empty.html", self.out.parent / "full.html"
        empty.write_text("\n", encoding="utf-8")
        full.write_text(self.GUIDE, encoding="utf-8")
        with redirect_stdout(io.StringIO()) as said:
            self.assertEqual([self.site.read_guide(p) for p in (None, empty, self.out.parent / "none.html")], ["", "", ""])
        self.assertEqual(said.getvalue().count("没拿到说明书"), 2)
        self.assertEqual(self.site.read_guide(full), self.GUIDE.strip())


if __name__ == "__main__":
    unittest.main()
