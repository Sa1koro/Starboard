import sqlite3
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import patch

from xiaohui.lore_db import StrinovaLoreDB

LIBRARY = Path(__file__).resolve().parents[1] / "data" / "strinova_lore.sqlite3"


class LoreRankingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = StrinovaLoreDB(LIBRARY)

    def both_paths(self, text, quoted="", limit=4):
        titles, active = self.db.detect_entities(text, quoted)
        self.assertTrue(active, text)
        query = f"{text} {quoted}".strip()
        pre = self.db.retrieve_for_entities(titles, query_hint=query, limit=limit)
        tool = self.db.search(query, limit=limit)
        for hits in (pre, tool):
            self.assertTrue(hits, query)
            self.assertLessEqual(len(hits), limit)
            self.assertEqual(len(hits), len(set(hits)))
        return pre, tool

    def test_scene_without_season_or_exact_wording(self):
        for text, quoted in (
            ("米雪儿去没去过你家住院？", ""),
            ("米雪儿 星庇所 住院", ""),
            ("她在你那儿住过院吗？", "米雪儿·李"),
            ("猫猫在星庇所住院过吗？", ""),
        ):
            with self.subTest(text=text):
                for hits in self.both_paths(text, quoted):
                    self.assertIn("第4赛季", hits[0].splitlines()[0])
                    self.assertIn("三号病人", hits[0])
                    self.assertTrue(any("**EP9" in hit for hit in hits))

    def test_season_and_continuing_episode(self):
        for label in ("第四赛季第九集", "第4赛季 EP9", "S4EP9"):
            with self.subTest(label=label):
                for hits in self.both_paths(f"{label} 米雪儿 住院", limit=2):
                    self.assertIn("三号病人", hits[0])
                    self.assertIn("**EP9", hits[1])
        for hits in self.both_paths("第三赛季 EP9"):
            self.assertIn("**EP9", hits[0])
            self.assertTrue(all("第3赛季" in hit for hit in hits))

    def test_canonical_location_and_archive_passages(self):
        for query in ("88区 科摩斯塔", "纽特朗88区的科摩斯塔发生了什么？"):
            with self.subTest(query=query):
                for hits in self.both_paths(query):
                    self.assertIn("第2赛季", hits[0].splitlines()[0])
                    self.assertTrue("88区" in hits[0] and "科摩斯塔" in hits[0])
        for hits in self.both_paths("你星庇所楼顶不是号称 88区最佳天文观测点？"):
            self.assertIn("第二好", hits[0])
        for hits in self.both_paths("星庇所的屋顶是第几好的观星场地？"):
            self.assertIn("星绘/档案馆", hits[0])
            self.assertIn("第二好", hits[0])
        self.assertIn("星绘/档案馆", self.db.search("观星 第二好", limit=1)[0])

    def test_character_story_prefers_own_pages_over_passing_mentions(self):
        for hits in self.both_paths("香奈美 剧情"):
            self.assertIn("/香奈美", hits[0].splitlines()[0])
            self.assertGreater(len({hit.splitlines()[0] for hit in hits}), 1)

    def test_skills_and_personal_notes_still_work(self):
        for hits in self.both_paths("星绘 主动技能 守护星芒 觉醒"):
            self.assertIn("临时护甲等量的护甲值", hits[0])
        for hits in self.both_paths("星绘 第四赛季 主动技能"):
            self.assertIn("角色技能", hits[0].splitlines()[0])
        for hits in self.both_paths("星绘，你是谁？"):
            self.assertIn("星绘·我是谁", hits[0])
        self.assertIn("金枪鱼", self.db.search("星芒咖啡 配方 金枪鱼")[0])

    def test_distinct_characters_and_overlapping_names(self):
        self.assertNotIn("拉薇", self.db.detect_entities("芙拉薇娅")[0])
        titles, _ = self.db.detect_entities("星绘、心夏、米雪儿、奥黛丽的技能")
        self.assertTrue({"星绘", "心夏", "米雪儿·李", "奥黛丽·格罗夫"}.issubset(titles))
        for first, second in (("芙拉薇娅", "拉薇"), ("米雪儿·李", "心夏")):
            with self.subTest(first=first, second=second):
                for hits in self.both_paths(f"{first}和{second}的主动技能", limit=2):
                    headers = {hit.splitlines()[0] for hit in hits}
                    for name in (first, second):
                        self.assertIn(f"【超弦体 | {name} | 角色技能】", headers)

    def test_banter_and_ambiguous_words(self):
        for text in (
            "星绘，今天吃什么？", "我不信明天会下令放假", "星绘，git push 报错了", "星绘，S3 怎么配？",
        ):
            self.assertEqual(self.db.detect_entities(text), ([], False))
        self.assertNotIn("明", self.db.detect_entities("米雪儿的技能说明")[0])
        titles, _ = self.db.detect_entities("卡丘里欧泊的信和剪刀手的令是什么关系？")
        self.assertTrue({"信", "令"}.issubset(titles))

    def test_rank_before_limiting_and_deduplicate(self):
        # An anonymous in-memory fixture: the only joint match occurs after 300 hits.
        with closing(sqlite3.connect(":memory:")) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute(
                "CREATE TABLE lore_chunks(id INTEGER PRIMARY KEY, title, category, "
                "section, priority, content)"
            )
            conn.executemany(
                "INSERT INTO lore_chunks VALUES(NULL, ?, '资料', '正文', 2, ?)",
                [("甲地", f"雨幕 {i}") for i in range(310)] + [("乙地", "雨幕 纸鹤")] * 2,
            )
            with patch.object(self.db, "_connect", return_value=nullcontext(conn)):
                hits = self.db.search("雨幕 纸鹤", limit=3)
        self.assertEqual(hits[0], "雨幕 纸鹤")
        self.assertEqual(len(set(hits)), 3)
        self.assertEqual(self.db.search("雨幕", limit=0), [])
        self.assertEqual(self.db.retrieve_for_entities([], "住院"), [])
