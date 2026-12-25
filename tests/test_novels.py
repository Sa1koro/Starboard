import tempfile
import unittest
from pathlib import Path

from extensions.library.novels import NovelIndex


class NovelIndexTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_voice_stays_with_the_opening_and_setting_follows_the_turn(self):
        text = (
            "创作声明：只为测试的前言。\n正文\n"
            "“前辈，烟花大会的票还在吗？”星绘轻轻碰了碰口袋，指尖摸到纸票的两个小角。\n"
            "——————\n"
            "天文馆的旋转穹顶渐渐打开，架子上的光学望远镜已经对准了南方的天空。\n"
            "——————\n"
            "“这一班要迟到了。”星绘朝前面的公交站台跑去，公交车的后门已经开始关闭。"
        )
        (self.folder / "a.txt").write_text(text, encoding="utf-8-sig")
        (self.folder / "duplicate.txt").write_text(text, encoding="gb18030")
        index = NovelIndex.from_directory(self.folder)
        self.assertEqual((index.books, len(index.passages)), (1, 3))
        first = index.references("烟花大会", "天文馆的光学望远镜")
        second = index.references("烟花大会", "公交站台的公交车")
        self.assertIn("纸票", first)
        self.assertIn("穹顶", first)
        self.assertNotIn("公交", first)
        self.assertIn("纸票", second)
        self.assertIn("公交", second)
        self.assertNotIn("穹顶", second)
        self.assertNotIn("前言", first + second)

    def test_index_preserves_rated_passage_and_both_neighbours(self):
        scene = (
            "星绘拉开抽屉，翻出一张褪色的电影票。\n"
            "“原来是那部标了 R-18 的旧电影。”她看着票根说。\n"
            "窗外传来了电影院散场的铃声。"
        )
        (self.folder / "cinema.txt").write_text(scene, encoding="utf-8")
        index = NovelIndex.from_directory(self.folder)
        self.assertEqual(index.passages, [scene])
        self.assertIn(scene, index.references("电影院", "电影票"))

    def test_empty_folder_bad_file_and_long_unbroken_paragraphs(self):
        empty = NovelIndex.from_directory(self.folder / "missing")
        self.assertEqual(empty.references("星绘", "星绘"), "")
        (self.folder / "bad.txt").write_bytes(b"\xff")
        (self.folder / "memo.txt").write_text("题主的考据和论证。" * 12, encoding="utf-8")
        (self.folder / "long.txt").write_text(
            "星绘说：“一起出发吧。”" * 170, encoding="gb18030"
        )
        index = NovelIndex.from_directory(self.folder)
        self.assertEqual((index.books, index.skipped), (1, 2))
        self.assertLessEqual(max(map(len, index.passages)), 520)
        self.assertLess(len(index.references("出发", "星绘")), 1100)


if __name__ == "__main__":
    unittest.main()
