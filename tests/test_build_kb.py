import json
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from wiki.scripts.build_clean_kb import (
    MAINTENANCE_CATEGORY,
    NOISE_LINE_RE,
    build_all,
    clean_markdown,
    pack_lines,
    split_sections,
)

LIBRARY = Path(__file__).resolve().parents[1] / "data" / "strinova_lore.sqlite3"


class TableTests(unittest.TestCase):
    def test_dialogue_becomes_speaker_lines_without_the_japanese_copy(self):
        page = """
| 绯莎 | 要战吗？那么…… |
| --- | --- |
| | 戦うか？では…… |
| （夜色之下的港口。） | |
| 星绘 | 等一下！ |
"""
        self.assertEqual(
            clean_markdown(page).splitlines(),
            ["绯莎：要战吗？那么……", "（夜色之下的港口。）", "星绘：等一下！"],
        )

    def test_line_that_exists_only_in_japanese_stays(self):
        page = "| 默认交谈 | どうした？ |\n| --- | --- |\n| 战斗胜利 | やった！ |"
        self.assertEqual(
            clean_markdown(page).splitlines(), ["默认交谈：どうした？", "战斗胜利：やった！"]
        )

    def test_wide_table_names_its_columns_once(self):
        page = """
| 皮肤 | 品质 | 简介 |
| --- | --- | --- |
| 雷火 | 精致 | 橙灰交错 |

| 皮肤 | 品质 | 简介 |
| --- | --- | --- |
| 错觉 | 精致 | 蓝色调 |
"""
        self.assertEqual(
            clean_markdown(page).splitlines(),
            ["〔皮肤｜品质｜简介〕", "雷火：精致；橙灰交错", "错觉：精致；蓝色调"],
        )

    def test_numbers_keep_the_mode_they_belong_to(self):
        page = """
爆破入侵/极限推进

|  |  |
| --- | --- |
| 冷却时间 | 25秒⇒17秒 |
| 存储上限 | 2个⇒3个 |

弦区争夺-变化

|  |  |
| --- | --- |
| 冷却时间 | 23秒⇒15秒 |
"""
        self.assertEqual(
            clean_markdown(page).splitlines(),
            [
                "爆破入侵/极限推进：冷却时间 25秒⇒17秒；存储上限 2个⇒3个",
                "弦区争夺-变化：冷却时间 23秒⇒15秒",
            ],
        )

    def test_tab_captions_move_to_their_own_panels(self):
        page = """
- 好感度1
- 好感度2

| 心夏 | 早上好。 |
| --- | --- |

| 心夏 | 又见面了。 |
| --- | --- |
"""
        self.assertEqual(
            clean_markdown(page).splitlines(),
            ["**好感度1**", "心夏：早上好。", "**好感度2**", "心夏：又见面了。"],
        )


class SkillTests(unittest.TestCase):
    PAGE = """
## 角色技能

- 技能描述
- 技能视频演示
- 技能解析
- 技能数值

| 主动技能 | |
| --- | --- |
| 守护星芒 | 增加临时护甲 |
| 战术技能 | |
| 塑甲星芒 | 制造恢复区域 |

**主动技能**

**战术技能**

**主动技能**

释放半径为30米。
觉醒三生效后，额外恢复护甲。

**战术技能**

持续时间为1秒。

**主动技能**

爆破入侵

|  |  |
| --- | --- |
| 冷却时间 | 25秒 |
"""

    def test_explanation_and_numbers_meet_under_the_skill_name(self):
        self.assertEqual(
            clean_markdown(self.PAGE).splitlines(),
            [
                "## 角色技能",
                "主动技能·守护星芒：增加临时护甲",
                "战术技能·塑甲星芒：制造恢复区域",
                "**主动技能·守护星芒**",
                "释放半径为30米。",
                "觉醒三生效后，额外恢复护甲。",
                "爆破入侵：冷却时间 25秒",
                "**战术技能·塑甲星芒**",
                "持续时间为1秒。",
            ],
        )

    @staticmethod
    def upgrades(*modes, armor=("100点", "160点")):
        tabs = "\n".join(f"- {mode}" for mode in modes)
        blocks = "\n".join(
            f"""
护甲

重型护甲

250

护甲值上限：80点→{value}

|  |
| --- |
| 011 |
| 觉醒1： |
| 塑甲流星 |
| 附加护甲回复效果 |

|  |
| --- |
| 311 |
| 觉醒2： |
| 闪耀星光 |
| 护甲被破坏时致盲敌人 |

SUPERSTRING STATS*超弦体数值*

移动速度55
"""
            for value in armor
        )
        return f"## 弦能增幅网络\n\n{tabs}\n展开全部属性变化\n{blocks}"

    def test_upgrades_take_one_line_and_later_modes_list_differences(self):
        self.assertEqual(
            clean_markdown(self.upgrades("爆破模式", "极限推进模式")).splitlines(),
            [
                "## 弦能增幅网络",
                "**爆破模式**",
                "护甲·重型护甲（消耗250）：护甲值上限：80点→100点",
                "觉醒1·塑甲流星（011）：附加护甲回复效果",
                "觉醒2·闪耀星光（311）：护甲被破坏时致盲敌人",
                "超弦体数值：移动速度55",
                "**极限推进模式**",
                "除以下各项外与爆破模式相同",
                "护甲·重型护甲（消耗250）：护甲值上限：80点→160点",
            ],
        )

    def test_unmatched_mode_stops_the_build_instead_of_mixing_numbers(self):
        with self.assertRaisesRegex(ValueError, "do not match 2 blocks"):
            clean_markdown(self.upgrades("爆破模式"))


class LayoutTests(unittest.TestCase):
    def test_navigation_buttons_and_copies_disappear(self):
        page = """
- 星绘
- 语音
- 画廊

查看奖励
展开
**查看 [北极星](./北极星.md) 的说明**
星庇所位于88区。
星庇所位于88区。
身份**守护星芒**
"""
        self.assertEqual(
            clean_markdown(page, title="星绘").splitlines(),
            ["**查看 北极星 的说明**", "星庇所位于88区。", "身份：守护星芒"],
        )

    def test_pieces_keep_every_line_and_repeat_their_heading(self):
        lines = ["**EP1：开端**", *(f"星绘：第{i}句台词。" for i in range(60))]
        pieces = pack_lines(lines, 200, overlap=True)
        self.assertGreater(len(pieces), 1)
        self.assertEqual(set(lines), set("\n".join(pieces).split("\n")) - {"**EP1：开端**（续）"})
        self.assertTrue(all(p.startswith("**EP1：开端**（续）\n") for p in pieces[1:]))
        self.assertTrue(all(len(p) <= 260 for p in pieces))
        for before, after in zip(pieces, pieces[1:]):
            self.assertEqual(before.splitlines()[-1], after.splitlines()[1])

    def test_split_table_repeats_its_columns(self):
        lines = ["〔皮肤｜品质〕", *(f"第{i}款外观：精致" for i in range(40))]
        pieces = pack_lines(lines, 150, overlap=True)
        self.assertGreater(len(pieces), 1)
        self.assertTrue(all(p.startswith("〔皮肤｜品质〕") for p in pieces))

    def test_heading_alone_is_no_section_but_a_short_fact_is(self):
        md = "## 背景\n### 空\n### 地图\n狄拉克矿区"
        self.assertEqual(
            [(c["section"], c["content"]) for c in split_sections("地图", "地图", md)],
            [("背景 > 地图", "【地图 | 地图 | 背景 > 地图】\n狄拉克矿区")],
        )


class CategoryTests(unittest.TestCase):
    def test_broken_file_tag_neither_hides_nor_labels_a_character(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            (source / "pages").mkdir(parents=True)
            body = "## 角色\n这位搜查官在欧泊执勤，负责保护同伴，也常去星庇所探望朋友。"
            pages = []
            for title, categories in (
                ("信", [MAINTENANCE_CATEGORY, "超弦体"]),
                ("联名徽章", ["相关周边"]),
            ):
                (source / "pages" / f"{title}.md").write_text(body, encoding="utf8")
                pages.append(
                    {"title": title, "categories": categories, "file": f"pages/{title}.md"}
                )
            (source / "index.json").write_text(
                json.dumps({"page_count": len(pages), "pages": pages}), encoding="utf8"
            )
            notes = Path(temp) / "notes.json"
            notes.write_text(json.dumps([{"title": "笔记", "body": "正文"}]), encoding="utf8")
            result = build_all(source, Path(temp) / "out", notes, community=None)
            self.assertEqual((result["kept_pages"], result["skipped_pages"]), (1, 1))
            with closing(sqlite3.connect(Path(temp) / "out" / LIBRARY.name)) as conn:
                rows = conn.execute("SELECT title, category FROM lore_chunks WHERE id > 1")
                self.assertEqual(rows.fetchall(), [("信", "超弦体")])


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with closing(sqlite3.connect(LIBRARY.as_uri() + "?mode=ro", uri=True)) as conn:
            cls.rows = conn.execute("SELECT title, section, content FROM lore_chunks").fetchall()

    def test_chunks_are_short_plain_text(self):
        formula = 0
        for title, section, content in self.rows:
            header, _, body = content.partition("\n")
            lines = body.split("\n")
            with self.subTest(title=title, section=section):
                self.assertLess(len(content), 900)
                self.assertFalse(any(NOISE_LINE_RE.fullmatch(x.strip()) for x in lines))
                self.assertFalse([x for x, y in zip(lines, lines[1:]) if x == y])
                self.assertIsNone(re.search(r"\| *:?-{3}|\]\(|^\|", body, re.M))
                formula += "|" in body
        self.assertLess(formula, 5)

    def test_mode_specific_numbers_are_labelled(self):
        text = "\n".join(c for t, s, c in self.rows if (t, s) == ("星绘", "弦能增幅网络"))
        blast, rest = text.split("**极限推进模式**")
        self.assertIn("80点→100点（+20）", blast)
        self.assertNotIn("80点→160点（+80）", blast)
        self.assertIn("80点→160点（+80）", rest)
        skills = "\n".join(c for t, s, c in self.rows if (t, s) == ("星绘", "角色技能"))
        self.assertIn("弦区争夺-变化：冷却时间 23秒⇒15秒", skills)


if __name__ == "__main__":
    unittest.main()
