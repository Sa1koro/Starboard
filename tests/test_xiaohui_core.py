import tempfile
import unittest
from pathlib import Path

from xiaohui.lore_db import StrinovaLoreDB
from xiaohui.memory import (
    GroupMemoryStore,
    compact_image_blocks,
    strip_historical_group_reminders_from_contexts,
)
from xiaohui.router import (
    MODE_ASSISTANT,
    MODE_CASUAL,
    MODE_LORE,
    classify_intent,
    sanitize_casual_reply,
)

LORE_DB_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "strinova_lore.sqlite3"
)


class LoreDBTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = StrinovaLoreDB(LORE_DB_PATH)

    def test_lore_db_populated_and_purified(self):
        self.assertGreater(self.db.chunk_count, 2000)
        # Ensure seiyuu pages and meme fanfics are excluded
        with self.db._connect() as conn:
            seiyuu = conn.execute(
                "SELECT COUNT(*) FROM lore_chunks WHERE title IN ('松冈祯丞', '高桥李依', '今天是你和香奈美大喜的日子')"
            ).fetchone()[0]
            self.assertEqual(seiyuu, 0)
            # Ensure repeated AA scraped spans were deduplicated
            dup = conn.execute(
                "SELECT COUNT(*) FROM lore_chunks WHERE content LIKE '%所以就算想要可乐味，也不是办不到哦？所以就算想要可乐味%'"
            ).fetchone()[0]
            self.assertEqual(dup, 0)

    def test_entity_detection_prevents_false_positives(self):
        # Ambiguous daily Chinese containing 信 / 明 / 令 must NOT trigger Strinova lore
        titles, should_lore = self.db.detect_entities("我不信明天老板会下令放假")
        self.assertFalse(should_lore)
        self.assertEqual(titles, [])

        # Merely calling the bot's name in daily/tech chat must NOT force lore mode
        titles, should_lore = self.db.detect_entities("星绘，帮我看看为什么 nginx 502 报错？")
        self.assertFalse(should_lore)

        # Asking about Xinghui's own lore DOES trigger lore mode
        titles, should_lore = self.db.detect_entities("星绘，你当初为什么要离开欧泊创办星庇所呀？")
        self.assertTrue(should_lore)
        self.assertIn("星庇所", titles)

        # Contextual single-char characters DO trigger when paired with Strinova context
        titles, should_lore = self.db.detect_entities("卡丘里欧泊的信和剪刀手的令是什么关系？")
        self.assertTrue(should_lore)
        self.assertTrue(any("信" in t for t in titles))
        self.assertIn("令", titles)

    def test_search_returns_accurate_facts(self):
        hits = self.db.search("星绘 主动技能 守护星芒 觉醒")
        self.assertTrue(hits)
        joined = "\n".join(hits)
        self.assertIn("临时护甲等量的护甲值", joined)
        self.assertNotIn("更新改动历史", joined)

        coffee_hits = self.db.search("星芒咖啡 配方 金枪鱼")
        self.assertTrue(coffee_hits)
        self.assertIn("金枪鱼", "\n".join(coffee_hits))


class RouterTests(unittest.TestCase):
    def test_real_group_chat_routing(self):
        # Casual group remarks from real logs -> MODE_CASUAL
        for msg in (
            "我昨天把ds4.1f，hy4f都整到限制了",
            "睡会觉上班",
            "都不玩",
            "那用不起啊",
            "上号！",
            "你好话唠",
            "你说这个谁懂啊",
            "我让你学图里的动作",
        ):
            self.assertEqual(classify_intent(msg), MODE_CASUAL, msg)

        # AI model comparison, search requests & character identification -> MODE_ASSISTANT
        self.assertEqual(
            classify_intent("hy4 flash和qwen4-35B-A3B哪个更智能？"),
            MODE_ASSISTANT,
        )
        self.assertEqual(
            classify_intent("这图里是啥角色"),
            MODE_ASSISTANT,
        )
        self.assertEqual(
            classify_intent("那你去搜搜看"),
            MODE_ASSISTANT,
        )

        # Serious technical / constructive discussions -> MODE_ASSISTANT
        self.assertEqual(
            classify_intent("怎么用 docker-compose 双节点加 nginx 和 keepalived 配置高可用方案？"),
            MODE_ASSISTANT,
        )
        self.assertEqual(
            classify_intent(
                "真要塞进游戏或影视的制作管线，还得骨架重定向——必须先做 Retargeting，而论文自己也还没解决异构骨架的问题。物理穿帮还得靠 IK 修。"
            ),
            MODE_ASSISTANT,
        )
        self.assertEqual(
            classify_intent("wise 怎么申请美元虚拟卡来绑定订阅？有什么风控坑需要注意吗？"),
            MODE_ASSISTANT,
        )

        # Lore hit -> MODE_LORE
        self.assertEqual(
            classify_intent("崩溃症和逆弦化是什么关系？", has_lore_hit=True),
            MODE_LORE,
        )

    def test_casual_stage_direction_sanitizer(self):
        slop = (
            "（轻轻\"呀\"了一声，把手指交叠在身前，慢慢地说）\n\n"
            "两个都用到限制啦？前辈这是把免费额度薅干了呀🌿\n\n"
            "（轻轻点头）今晚先歇会儿吧🌟"
        )
        cleaned = sanitize_casual_reply(slop)
        self.assertNotIn("手指交叠", cleaned)
        self.assertNotIn("轻轻点头", cleaned)
        self.assertNotIn("🌿", cleaned)
        self.assertNotIn("🌟", cleaned)
        self.assertIn("两个都用到限制啦", cleaned)


class GroupMemoryTests(unittest.TestCase):
    def test_image_caption_compaction_preserves_titles(self):
        verbose = (
            "[群友甲/10:52:12]: [Image: 这是一张手机端企查查APP的深色主题页面截图，具体内容如下：\n"
            "1. 顶部区域：手机状态栏显示时间为10:51:56，有5G网络；\n"
            "2. 文章主体：标题为《湖北一企业拟用AI降低员工工作时长，鼓励大家少工作多旅游》，"
            "正文长达五百字的详细描述……]"
        )
        compacted = compact_image_blocks(verbose, max_chars=90)
        self.assertLess(len(compacted), 130)
        self.assertIn("《湖北一企业拟用AI降低员工工作时长，鼓励大家少工作多旅游》", compacted)

    def test_three_tier_memory_and_context_scrubbing(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = GroupMemoryStore(Path(tmp) / "mem.sqlite3")
            umo = "qq:GroupMessage:12345"
            for i in range(12):
                store.record_message(umo, "u1", "小明", f"装机测试第{i}步")
            store.commit_digest(
                umo,
                max_msg_id=10,
                msg_count=10,
                digest_text="小明在群里分享装机与刷BIOS经过，大家调侃他上班装电脑。",
                member_notes=[{"sender_id": "u1", "nickname": "小明", "note": "热衷装机与数码，喜欢测试配置"}],
            )

            raw_lines = "\n".join(
                f"[群友{i%4}/11:{i:02d}:00]: 测试群聊发言内容 {i}" for i in range(35)
            )
            tiered = store.build_tiered_group_context(
                umo, raw_lines, sender_id="u1", hot_window=10, max_digests=3
            )
            self.assertIn("【群友印象小档案】", tiered)
            self.assertIn("热衷装机与数码", tiered)
            self.assertIn("【近期群话题脉络便签】", tiered)
            self.assertIn("【较早群友发言速览（共折叠 25 条）】", tiered)
            self.assertIn("【最近群聊鲜活现场（最新 10 条）】", tiered)

            # Verify historical context scrubbing
            contexts = [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "你好"},
                        {
                            "type": "text",
                            "text": "<system_reminder>You are in a group chat. Belows are group chat context after your last reply:\n--- BEGIN CONTEXT---\nhuge dump\n--- END CONTEXT ---\n</system_reminder>",
                        },
                    ],
                }
            ]
            removed = strip_historical_group_reminders_from_contexts(contexts)
            self.assertEqual(removed, 1)
            self.assertEqual(len(contexts[0]["content"]), 1)


if __name__ == "__main__":
    unittest.main()
