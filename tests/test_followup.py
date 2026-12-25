import unittest

from xiaohui.followup import ReplyWindow, select_window, shared_words


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.window = ReplyWindow("Alice", "test", 10, 2, False, "")

    def test_repeated_join_uses_participants_and_recency_instead_of_filler(self):
        dream = ReplyWindow("Alice", "test", 10, 2, False, "", question_text="那我呢？", reply="你也做梦了呀。")
        dinner = ReplyWindow("Bob", "test", 15, 2, True, "吃喝", question_text="晚饭吃啥", reply="吃碗面吗？")

        def choose(sender, text):
            return select_window([dream, dinner], sender, text, 20, 90, review=True, turn=3)[0]

        self.assertFalse(shared_words("那我呢？", "那我呢"))
        self.assertIs(choose("Bob", "那我呢"), dinner)
        self.assertIs(choose("Alice", "那我呢"), dream)
        self.assertIs(choose("Cathy", "那我呢？"), dinner)
        self.assertIs(choose("Bob", "你怎么知道我做的梦"), dream)

    def test_implicit_reply_despite_an_unrelated_picture(self):
        self.assertEqual(self.window.classify("Bob", "", 35, 90, media=True), "ignore")
        self.assertEqual(
            self.window.classify("Alice", "你都不说喜欢我😡我讨厌你", 36, 90),
            "continue",
        )
        self.assertEqual(self.window.classify("Alice", "然后呢", 36, 90), "stop")
        self.assertEqual(self.window.classify("Bob", "哈哈", 37, 90), "stop")

    def test_other_sender_and_new_topic(self):
        self.assertEqual(
            self.window.classify("Bob", "你都不说喜欢我😡我讨厌你", 36, 90), "stop"
        )
        for msg in (
            "今天这张显卡多少钱",
            "@朋友 你怎么还没来",
            "你们说今晚吃什么",
            "嗯嗯",
            "哈哈哈",
            "谢谢",
            "6",
            "我下了",
            "/provider",
            "你是个好人",
            "你刚才发的验证码",
            "对了你刚才吃饭了吗",
            "这句是群友说的“你喜欢我”",
        ):
            self.assertEqual(self.window.classify("Alice", msg, 36, 90), "stop", msg)
        self.assertEqual(
            self.window.classify(
                "Alice", "你怎么还没来", 36, 90, directed_elsewhere=True
            ),
            "stop",
        )
        self.assertEqual(
            self.window.classify("Alice", "继续说", 36, 90, media=True), "stop"
        )

    def test_real_answers_to_bot_question(self):
        self.assertEqual(
            self.window.classify("Alice", "打算拿来做群聊机器人", 36, 90), "stop"
        )
        self.window.asked = True
        for t in (
            "打算拿来做群聊机器人",
            "我准备拿来给你用",
            "本地跑",
            "第二个",
            "当然是你啊",
            "吃过了",
        ):
            self.assertEqual(self.window.classify("Alice", t, 36, 90), "continue", t)
        self.assertEqual(
            self.window.classify("Alice", "我准备给电脑换显卡", 36, 90), "stop"
        )
        self.assertEqual(self.window.classify("Alice", "本地跑", 88, 90), "stop")

    def test_expiry_and_hush(self):
        self.assertEqual(self.window.classify("Alice", "那你呢", 101, 90), "stop")
        self.assertEqual(self.window.classify("Alice", "别再说话了", 11, 90), "quiet")
        self.assertEqual(
            self.window.classify("Alice", "你都不说喜欢我", 100, 90), "continue"
        )
        self.window.remaining = 0
        self.assertEqual(self.window.classify("Alice", "你刚才说什么", 12, 90), "stop")

    def test_short_prompts_and_answers_have_different_boundaries(self):
        for text in ("继续", "还有吗", "细说", "？", "啥意思"):
            self.assertEqual(self.window.classify("Alice", text, 20, 90), "continue")
            other = ReplyWindow("Alice", "test", 10, 2, False, "")
            self.assertIn(other.classify("Bob", text, 20, 90), ("ignore", "stop"))
        self.assertEqual(self.window.classify("Alice", "好", 20, 90), "stop")
        self.window.asked = True
        for text in ("行", "要", "对", "好", "嗯", "都行"):
            self.assertEqual(self.window.classify("Alice", text, 20, 90), "continue")
        for text in ("谢谢", "不用了", "晚安", "我下了", "大家上号吗"):
            self.assertEqual(self.window.classify("Alice", text, 20, 90, allow_review=True), "stop")
