"""The lore library in the browser: design/site/lore.js against the plugin's own lookup.

The trial page on the site has no backend, so lore.js repeats xiaohui/lore_db.py and the lore half
of xiaohui/panel.py in JavaScript. Here both sides answer the same requests over the bundled library
and have to agree to the letter: which names a sentence carries, which passages come back and in
what order, every entry with its neighbours, every page of the lists, and the refusals.

Needs Node to run lore.js. Without it the comparison is skipped, except on CI, where it fails."""

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from xiaohui.lore_db import StrinovaLoreDB
from xiaohui.panel import Panel

ROOT = Path(__file__).resolve().parents[1]
LORE_JS = ROOT / "design" / "site" / "lore.js"

# Runs lore.js the way the page does: the data file sets a global, then the library is opened over it.
DRIVER = """
const fs = require("fs");
const [script, data, jobs] = process.argv.slice(2);
global.window = {};
require(data);
const lore = require(script).open(global.window.StarboardLoreData);
const out = JSON.parse(fs.readFileSync(jobs, "utf8")).map(function (job) {
  if (job.kind === "ask") return lore.ask(job.body);
  if (job.kind === "titles") return lore.titles(job.text);
  if (job.kind === "entity") return lore.entityHits(job.titles, job.hint, job.limit, job.chars);
  return lore.searchHits(job.q, job.limit, job.chars, job.seen);
});
process.stdout.write(JSON.stringify(out));
"""

SENTENCES = [
    # names, other names for them, and her own names with and without a reason to look her up
    "小绘，守护星芒冷却要多久", "星绘的盾到底是怎么算的啊", "芙拉薇娅", "北极星", "北极星是谁的武器", "你是谁", "小绘自我介绍一下",
    "小绘在吗", "小绘精灵帮我看看", "Celestia 是谁", "celestia的武器", "excelestial", "星绘星绘星绘星绘", "星绘、心夏、米雪儿、奥黛丽的技能",
    "朝露公馆", "星空板", "星庇所在哪", "星绘的母亲", "星绘几岁 生日哪天", "星绘身高体重声优", "意识修补法", "欧泊的轮回计划", "崩溃症怎么治",
    # weak names need a game word nearby, and a few everyday words must not count as one
    "引航者是什么", "卡拉彼丘里的引航者", "卡丘里欧泊的信和剪刀手的令是什么关系？", "米雪儿的技能说明", "明天上号吗", "微信发我",
    "卡丘的指令和命令", "超弦体有哪些阵营", "乌尔比诺和剪刀手谁强", "弦化之后护甲怎么算", "推车图怎么打", "爆破模式规则",
    "唐猫是谁", "唐猫和糖猫是什么关系", "唐猫又在滋人了", "卡丘社区有哪些黑话", "米雪儿的外号", "只会划手手喵",
    "卡丘里的哈基米", "哈基米额度用完了", "卡丘的蝴蝶结", "蝴蝶三觉", "唐猫三觉", "星绘一觉", "卡丘的老玛和鲨鱼是谁",
    "老玛是哪个角色", "猫猫一觉醒来跑了", "唐猫的喵言喵语", "你喷我也没用喵",
    # skills: by kind, by name, awakenings, with and without a character
    "守护星芒三个觉醒都是什么效果？", "星绘的大招是什么", "米雪儿的被动技能", "白墨和香奈美的主动技能", "星绘的觉醒1和觉醒2", "终极技能·星空之门",
    "战术技能是什么", "主动 被动 大招 战术", "技能", "觉醒", "大招", "塑甲星芒", "星弦甲生是什么",
    # seasons and episodes, written every way people write them
    "星绘，S3 怎么配？", "第2赛季", "第3赛季", "第4赛季 EP9", "S4EP9", "第三赛季 EP9", "第十赛季讲了什么", "第１赛季", "第 2 季剧情", "3赛季",
    "s2 剧情", "这是 class3 的问题", "ep.3 讲了啥", "第3集", "第0季", "赛季剧情 第一集", "S9", "s2s3",
    # what happened to whom, hospital stays, stargazing
    "纽特朗88区的科摩斯塔发生了什么？", "88区 科摩斯塔", "你星庇所楼顶不是号称 88区最佳天文观测点？", "观星 第二好", "米雪儿住过院吗",
    "谁在你们那儿住院了", "你们家收治过哪些病人", "星绘和米雪儿是怎么认识的", "奥黛丽为什么投资星庇所", "白墨受伤那次发生了什么",
    "心夏去过屋顶看星星吗", "誓约剧情", "星绘誓约", "羁绊剧情 第一颗星", "活动剧情 夏日", "档案馆", "卡丘通讯", "剧情", "星绘 故事",
    # free text search, and sentences that have nothing to do with the game
    "星芒咖啡 配方 金枪鱼", "雨幕 纸鹤", "星绘，git push 报错了", "README.md 怎么写", "docker-compose up -d 报错", "a_b", "__init__", "v0.5.5 更新了什么",
    "The quick brown fox", "ÀB İstanbul", "😀😀 星绘 😀", "今天吃什么", "帮我看看这段 Python 代码", "他说的那个梗是什么意思来着我忘了你们记得吗",
    "ＳＴＲＩＮＯＶＡ 卡拉彼丘", "啊", "。", "？？？", "", "   ", "\u3000星绘\u3000", "星" * 501,
]


def site_build():
    spec = importlib.util.spec_from_file_location("starboard_site_build", ROOT / "tools" / "site_build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class BrowserLore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = site_build()
        cls.data = cls.build.lore_data()
        cls.library = StrinovaLoreDB(cls.build.LORE_DB)
        # The settings of a fresh install, which is what the trial page says it uses.
        conf = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf8"))
        settings = {key: item["default"] for key, item in conf.items() if "default" in item}
        cls.panel = Panel(NS(data_dir=ROOT, lore_db=cls.library, cfg=settings))
        cls.node = shutil.which("node")

    def answers(self, jobs):
        """What lore.js says to each job."""
        if not self.node:
            if os.environ.get("CI"):
                self.fail("Node is needed to run design/site/lore.js")
            self.skipTest("Node is not installed")
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            (folder / "driver.js").write_text(DRIVER, encoding="utf8")
            (folder / "lore-data.js").write_text(self.build.lore_script(self.data), encoding="utf8", newline="\n")
            (folder / "jobs.json").write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf8")
            run = subprocess.run(
                [self.node, "driver.js", str(LORE_JS), str(folder / "lore-data.js"), "jobs.json"],
                cwd=folder, capture_output=True, timeout=300,
            )
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf8", "replace")[-2000:])
        return json.loads(run.stdout.decode("utf8"))

    def expected(self, job):
        """What the plugin says to the same job."""
        if job["kind"] == "ask":
            return self.panel.lore("someone", job["body"])
        if job["kind"] == "titles":
            return self.library.detect_entities(job["text"])[0]
        if job["kind"] == "entity":
            return self.library.entity_hits(job["titles"], job["hint"], job["limit"], max_chars=job["chars"])
        return self.library.search_hits(job["q"], job["limit"], max_chars=job["chars"], exclude=set(job["seen"]))

    def compare(self, jobs):
        """Both sides answer every job. Returns the plugin's answers."""
        got = self.answers(jobs)
        self.assertEqual(len(got), len(jobs))
        ours = [json.loads(json.dumps(self.expected(job), ensure_ascii=False)) for job in jobs]
        for job, theirs, mine in zip(jobs, got, ours):
            with self.subTest(json.dumps(job, ensure_ascii=False)[:200]):
                self.assertEqual(theirs, mine)
        return ours

    def test_a_sentence_brings_the_same_names_and_passages(self):
        names = [alias for alias, _, _ in self.data["aliases"]]
        cast = self.data["characters"]
        pages = [title for title, _, _ in self.data["pages"]]
        sentences = list(dict.fromkeys(
            SENTENCES + names + pages[::9]
            + [f"{name}的技能是什么" for name in cast[::2]]
            + [f"{name}的剧情故事" for name in cast[1::2]]
            + [f"卡拉彼丘 {name}" for name in names[::4]]
        ))
        self.assertGreater(len(sentences), 250)
        jobs = [{"kind": "ask", "body": {"action": "probe", "q": text}} for text in sentences]
        jobs += [{"kind": "titles", "text": text} for text in sentences]
        # The sentences are worth their name only if most of them find something.
        found = self.compare(jobs)[: len(sentences)]
        self.assertGreater(sum(1 for f in found if f.get("hits") or f.get("search")), len(sentences) * 0.8)
        self.assertGreater(sum(1 for f in found if f.get("names")), len(sentences) * 0.5)

    def test_her_own_searches_keep_to_the_limit_and_skip_what_she_has_seen(self):
        jobs = []
        for text in SENTENCES[::4]:
            first = self.library.search_hits(text, 5)
            seen = [chunk for chunk, _ in first[:2]]
            for limit, chars in ((1, 0), (3, 300), (8, 0), (0, 0)):
                jobs.append({"kind": "search", "q": text, "limit": limit, "chars": chars, "seen": []})
            jobs.append({"kind": "search", "q": text, "limit": 5, "chars": 2200, "seen": seen})
            titles = self.library.detect_entities(text)[0]
            for limit, chars in ((1, 0), (4, 600), (6, 0)):
                jobs.append({"kind": "entity", "titles": titles, "hint": text, "limit": limit, "chars": chars})
        self.compare(jobs)

    def test_every_entry_opens_the_same(self):
        pages = self.data["pages"]
        jobs = [{"kind": "ask", "body": {"action": "entry", "title": title, "category": category}} for title, category, _ in pages]
        # From the alias table only the name is known, and a wrong category falls back to the entry's own.
        jobs += [{"kind": "ask", "body": {"action": "entry", "title": title}} for title, _, _ in pages[::7]]
        jobs += [{"kind": "ask", "body": {"action": "entry", "title": title, "category": "地图"}} for title, _, _ in pages[::9]]
        jobs.append({"kind": "ask", "body": {"action": "entry", "title": "没有这一条"}})
        jobs.append({"kind": "ask", "body": {"action": "entry", "title": "星" * 121}})
        linked = sum(1 for entry in self.compare(jobs)[: len(pages)] if entry["related"])
        self.assertGreater(linked, 60)

    def test_lists_turn_the_same_pages(self):
        ask = lambda **body: {"kind": "ask", "body": body}  # noqa: E731
        categories = [""] + sorted({category for _, category, _ in self.data["pages"]})
        jobs = [ask(action="overview")]
        for category in categories:
            for page in (1, 2, 3, 12):
                jobs.append(ask(action="entries", category=category, q="", page=page, size=30))
        for q in ("星", "绘", "a", "A", "ce", "CELESTIA", "88", "剧情", "/", "·", "《", "盾", "星理恵", "没有的", "é", " 星绘 "):
            for size in (30, 7):
                jobs.append(ask(action="entries", category="", q=q, page=1, size=size))
            jobs.append(ask(action="entries", category="超弦体", q=q, page=1, size=30))
            jobs.append(ask(action="aliases", q=q, page=1, size=50))
        for page in (1, 2, 3, 4, 99):
            jobs.append(ask(action="aliases", q="", page=page, size=50))
            jobs.append(ask(action="aliases", q="", page=page, size=9))
        jobs.append(ask(action="entries"))
        jobs.append(ask(action="aliases"))
        self.compare(jobs)

    def test_refusals_read_the_same(self):
        ask = lambda **body: {"kind": "ask", "body": body}  # noqa: E731
        self.compare([
            ask(action="entries", size=0), ask(action="entries", size=51), ask(action="entries", size="30"), ask(action="entries", size=None),
            ask(action="entries", page=0), ask(action="entries", page=1.5), ask(action="entries", page=True),
            ask(action="entries", q="星" * 61), ask(action="entries", category="类" * 41), ask(action="entries", q=7),
            ask(action="aliases", size=101), ask(action="aliases", q=["星"]),
            ask(action="probe"), ask(action="probe", q=" "), ask(action="probe", q="😀" * 500), ask(action="probe", q="😀" * 501),
            ask(action="forget"), ask(action="toString"), ask(action=""),
        ])

    def test_totals_on_the_page_are_the_library_s_own(self):
        stats = self.build.lore_stats(self.data)
        self.assertEqual(stats, self.panel.lore("someone", {"action": "overview"})["stats"])
        self.assertEqual(stats["chunks"], self.library.chunk_count)
        # What a fresh install would use, read from the settings schema and not written down twice.
        self.assertEqual(self.data["limits"], {"ahead": True, "top": 4, "chars": 2000, "search": 2200})

    def test_data_file_says_whose_work_it_is(self):
        script = self.build.lore_script(self.data)
        head = script.split("\n", 1)[0]
        self.assertTrue(head.startswith("/*") and head.endswith("*/"))
        for piece in ("卡拉彼丘 WIKI", "https://wiki.biligame.com/klbq/", "CC BY-NC-SA 4.0", "https://creativecommons.org/licenses/by-nc-sa/4.0/", "不得用于商业用途"):
            self.assertIn(piece, head)
        self.assertNotIn("*/", head[2:-2])
        # One assignment and nothing else: the page reads it with a plain script tag.
        body = script.split("\n", 1)[1]
        self.assertTrue(body.startswith("window.StarboardLoreData={") and body.endswith("};\n"))
        self.assertEqual(json.loads(body[len("window.StarboardLoreData="):-2]), json.loads(json.dumps(self.data)))

    def test_browser_copy_has_no_word_lists_of_its_own(self):
        # Cue words live in lore_db.py and travel in the data file. Copied into lore.js they would drift.
        source = LORE_JS.read_text(encoding="utf8")
        for cue in ("朝露公馆", "逆弦化", "住过院", "收治", "卡丘通讯", "被动技能", "乌尔比诺"):
            self.assertNotIn(cue, source)
        for moved in ("cues.game", "cues.self_lore", "cues.story", "cues.inpatient", "cues.care", "cues.skill_kinds", "cues.story_categories"):
            self.assertIn(moved, source)


if __name__ == "__main__":
    unittest.main()
