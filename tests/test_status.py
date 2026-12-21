import unittest
from collections import Counter

from xiaohui.status import WIDTH, Reading, Source, alerts, render, span, width


def reading(**changes):
    """A long-running, busy group: the largest numbers a line has to hold."""
    values = {
        "version": "v10.20.30",
        "uptime": 12 * 86400 + 23 * 3600,
        "lore": 2307,
        "active": True,
        "configured": True,
        "window": (180, 3),
        "counts": Counter(
            observed=128400, views=13700, requests=950, posted=420, cancelled=1300,
            skipped=9100, muted=12, repeat=31, direct=2050, followups=1260,
            greetings=88, planner=640,
        ),
        "modes": Counter(casual=1286, lore=1223, assistant=1214),
        "all_modes": Counter(casual=5286, lore=4223, assistant=3214),
        "search_on": True,
        "sources": [Source("必应"), Source("AnySearch")],
        "search": Counter(hits=812, miss=377),
        "pictures": Counter(seen=4021, caption=3980, follow=260, targeted=140, failed=12),
        "memory": {"messages": 521000, "digests": 30, "profiles": 190, "glossary": 256},
        "usage": Counter(responses=3400, input_cached=7100000, input_other=2900000, output=412000),
    }
    return Reading(**{**values, **changes})


TROUBLED = {
    "lore": 0,
    "planner": "llm",
    "planner_ready": False,
    "quiet": 2500,
    "digest_failures": 3,
    "sources": [Source("AnySearch（内置）", "quota", 1700), Source("必应")],
}


class StatusTests(unittest.TestCase):
    def test_every_line_fits_a_phone_bubble(self):
        cases = (
            reading(),
            reading(**TROUBLED),
            reading(active=False, memory=None, override="assistant"),
            reading(in_group=False, memory=None),
            Reading("v0.0.0", 0, 0),
        )
        for case in cases:
            for detail in (False, True):
                for line in render(case, detail).splitlines():
                    self.assertLessEqual(width(line), WIDTH, line)

    def test_short_reading_fits_one_screen(self):
        # A phone shows about 25 lines of chat. Even the largest numbers stay under that.
        self.assertLessEqual(len(render(reading()).splitlines()), 22)
        usual = reading(
            counts=Counter(observed=1284, views=37, posted=5, direct=20, followups=12),
            modes=Counter(casual=86, lore=23, assistant=14),
        )
        self.assertLessEqual(len(render(usual).splitlines()), 17)

    def test_healthy_group(self):
        text = render(reading(uptime=3 * 86400 + 4 * 3600 + 59))
        self.assertTrue(text.startswith("✦ 星绘弦序列 · v10.20.30\n弦序列稳定，运行 3 天 4 小时\n"))
        self.assertIn("\n【本次观测】\n听到 128,400 条\n  想接话 13,700 次\n", text)
        self.assertIn("\n点名 2,050 次，续聊 1,260 次\n主动开口 420 次\n", text)
        self.assertIn("\n【模式】自动\n闲聊 1,286\n卡丘 1,223\n认真 1,214\n", text)
        self.assertIn("\n卡丘设定 2,307 条\n群友 190 人，黑话 256 条\n摘要 30 段\n", text)
        self.assertNotIn("需要留意", text)
        self.assertTrue(text.endswith("\n详细读数：/xh_status 详细"))
        small = render(reading(modes=Counter(casual=86, lore=23, assistant=14)))
        self.assertIn("\n闲聊 86 / 卡丘 23 / 认真 14\n", small)

    def test_faults_are_named_in_plain_words(self):
        case = reading(**TROUBLED)
        self.assertEqual(
            alerts(case),
            [
                "卡丘设定库没读到，请重装插件包",
                "AnySearch（内置）额度用完，已换必应",
                "判断模型没配好，暂时只旁听",
                "被要求安静，还剩 41 分钟",
                "群聊摘要连续失败 3 次",
            ],
        )
        text = render(case)
        self.assertIn("\n5 处波动，运行 12 天 23 小时\n", text)
        self.assertIn("\n【需要留意】\n卡丘设定库没读到，请重装插件包\n", text)
        self.assertIn("\nAnySearch（内置）额度用完\n  已换必应\n", text)
        resting = reading(sources=[Source("百度", "rate_limit", 20)])
        self.assertEqual(alerts(resting), ["百度被限流，暂无替补"])
        self.assertEqual(
            alerts(reading(active=False)), ["察言观色已开，本群条件没配齐"]
        )
        self.assertEqual(alerts(reading(sources=[])), ["联网预查已开，没有可用来源"])
        self.assertEqual(alerts(reading(search_on=False, sources=[])), [])

    def test_detail_keeps_every_counter(self):
        text = render(reading(planner="llm", sources=TROUBLED["sources"]), detail=True)
        for line in (
            "察言观色：开",
            "起草 950 次，主动开口 420 次",
            "撤销 1,300 次，旁听 9,100 次",
            "静默 12 次，去重 31 次",
            "问候 88 次",
            "判断方式：轻量模型",
            "模型判断 640 次",
            "续聊窗口 180 秒，最多 3 轮",
            "本群",
            "全部会话",
            "【联网预查】开",
            "1. AnySearch（内置）：额度用完",
            "  停 28 分钟",
            "2. 必应",
            "命中 812 次，没查到 377 次",
            "收到 4,021 张，有图注 3,980 张",
            "追图 260 次，补读 140 次",
            "补读失败 12 次",
            "摘要 30 段，原话 521,000 条",
            "最终回复 3,400 条",
            "输入 10,000,000，缓存命中 71%",
            "输出 412,000",
            "只算最终回复，不是账单",
        ):
            self.assertIn(f"\n{line}\n", text + "\n", line)
        self.assertNotIn("详细读数", text)
        self.assertNotIn("模型判断", render(reading(), detail=True))

    def test_groups_without_participation_and_private_chats(self):
        off = render(reading(active=False, configured=False, memory=None, override="lore"))
        self.assertIn("\n察言观色：关，只回点名\n点名 2,050 次\n", off)
        self.assertIn("\n【模式】锁定「卡丘」\n", off)
        self.assertIn("\n群记忆：关\n", off)
        self.assertNotIn("听到", off)
        private = render(reading(in_group=False, active=False, memory=None))
        self.assertIn("\n私聊没有群聊读数\n", private)
        self.assertIn("闲聊 5,286", private)
        self.assertNotIn("群记忆", private)

    def test_span(self):
        self.assertEqual(span(59 * 60 + 59), "59 分钟")
        self.assertEqual(span(3600), "1 小时 0 分")
        self.assertEqual(span(86400 - 1), "23 小时 59 分")
        self.assertEqual(span(86400), "1 天 0 小时")
        self.assertIn("弦序列稳定，刚刚启动", render(reading(uptime=59)))


if __name__ == "__main__":
    unittest.main()
