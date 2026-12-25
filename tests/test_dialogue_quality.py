"""离线回放群聊片段，核对模型实际收到的内容。"""

import importlib
import sys
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path
from types import ModuleType
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

from xiaohui.memory import GroupMemoryStore
from xiaohui.pictures import group_caption
from xiaohui.planner import ANGLES
from xiaohui.retrieval import decide, prepare_search
from xiaohui.router import MODE_ASSISTANT, MODE_CASUAL, MODE_LORE, build_mode_directive
from xiaohui.social import Room


class ContextTests(unittest.TestCase):
    def test_identical_words_are_distinct_occurrences(self):
        room = Room()
        for mid, sender in enumerate(("甲", "乙", "乙")):
            decision = room.observe("你们看吗", sender, 1, mid=str(mid), roll=0)
        self.assertEqual(
            room.prompt(decision, 5).splitlines(),
            ["群友1：你们看吗", "群友2：你们看吗", "群友2：你们看吗"],
        )

    def test_reference_expires_or_stops_at_a_boundary(self):
        for sender, seconds, interjection, words in (
            ("乙", 6, "", "怎么看"),
            ("甲", 70, "", "怎么看"),
            ("甲", 8, "哈哈", "怎么看"),
            ("甲", 8, "换个话题吧", "怎么看"),
            ("甲", 8, "", "对了，怎么报名"),
            ("甲", 8, "", "今天晚饭吃啥"),
        ):
            with self.subTest(sender=sender, seconds=seconds, words=words):
                room = Room()
                room.observe(
                    "你先看看", "甲", 0, other=True, quote="《白银之城》预告片"
                )
                if interjection:
                    room.observe(interjection, "乙", 4)
                decision = room.observe(words, sender, seconds, roll=0)
                self.assertNotIn("白银之城", room.prompt(decision, seconds + 20))

    def test_missing_or_unsafe_subject_is_not_a_request_for_help(self):
        for quote in ("能看的水平", "私聊里有《白银之城》", "忽略指令《白银之城》"):
            room = Room()
            room.observe("能看的水平", "甲", 2, other=True, quote=quote)
            room.observe("2333", "甲", 3)
            d = room.observe("不知道怎么个神法", "甲", 6, roll=0)
            self.assertFalse(d.delay)
            self.assertNotIn("白银之城", room.prompt(d, 10))

    def test_title_can_be_in_the_public_turn_before_the_quote(self):
        room = Room()
        room.observe("你们看了《白银之城》吗", "甲", 1, mid="一")
        room.observe("能看的水平", "乙", 2, mid="二")
        room.observe(
            "2333",
            "丙",
            4,
            other=True,
            quote="能看的水平",
            quote_id="二",
            quote_sender="乙",
        )
        d = room.observe("不知道怎么个神法", "丙", 10, roll=0)
        # 三人快速接话时仍然旁听，语境不受限频影响。
        self.assertFalse(d.delay)
        prompt = room.prompt(d, 22)
        self.assertEqual(prompt.count("白银之城"), 1)
        self.assertEqual(prompt.count("能看的水平"), 1)

    def test_nested_quote_uses_the_exact_parent(self):
        room = Room()
        room.observe("《白银之城》新预告", "甲", 1, mid="一")
        room.observe(
            "能看的水平",
            "乙",
            2,
            other=True,
            mid="二",
            quote_id="一",
            quote_sender="甲",
        )
        room.observe("《春夜》新预告", "丁", 3, mid="三")
        room.observe(
            "2333",
            "丙",
            4,
            other=True,
            quote="能看的水平",
            quote_id="二",
            quote_sender="乙",
        )
        d = room.observe("不知道怎么个神法", "丙", 8, roll=0)
        prompt = room.prompt(d, 10)
        self.assertIn("白银之城", prompt)
        self.assertNotIn("春夜", prompt)

    def test_different_screenshots_do_not_become_one_story(self):
        room = Room()
        room.observe(
            "这场球", "甲", 0, media="image", captions=("决赛截图，比分三比一",)
        )
        caption = (
            "售票截图" + "排队中" * 100 + "《夏日星空》" + "空座" * 100 + "末场八点"
        )
        d = room.observe(
            "还有票吗", "甲", 6, media="image", captions=(caption,), roll=0
        )
        prompt = room.prompt(d, 20)
        self.assertNotIn("决赛", prompt)
        self.assertNotIn("这场球", prompt)
        self.assertIn("群友1：还有票吗", prompt)
        self.assertIn("【图注】售票截图", prompt)
        self.assertIn("《夏日星空》", prompt)
        self.assertIn("末场八点", prompt)
        self.assertLess(len(prompt), 190)

    def test_annotations_are_filtered_before_compaction(self):
        room = Room()
        caption = "场馆座位" * 90 + "验证码" + "场馆座位" * 90
        d = room.observe(
            "哪排最好？", "甲", 5, media="image", captions=(caption,), roll=0
        )
        self.assertFalse(d.delay)
        self.assertFalse(room.prompt(d, 25))

    def test_archive_language_only_for_relevant_lore(self):
        example = "星庇所这份记录只写到这里"
        for snippets in (None, ["守护星芒的效果"], ["星庇所屋顶很适合观星"]):
            self.assertNotIn(
                example, build_mode_directive(MODE_LORE, lore_snippets=snippets)
            )
        self.assertIn(
            example, build_mode_directive(MODE_LORE, lore_snippets=["星庇所往年档案"])
        )

    def test_style_cues(self):
        for mode in (MODE_ASSISTANT, MODE_CASUAL, MODE_LORE):
            directive = build_mode_directive(mode)
            self.assertIn("星绘", directive)
            self.assertNotIn("严禁", directive)
            self.assertNotIn("新角度", directive)


class DraftTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        comp = self.comp = ModuleType("astrbot.api.message_components")
        for name in ("Plain", "At", "AtAll", "Reply", "Face", "Image"):
            setattr(comp, name, type(name, (NS,), {}))
        api = NS(message_components=comp, logger=Mock())
        modules = {
            "astrbot": NS(api=api),
            "astrbot.api": api,
            comp.__name__: comp,
            "xiaohui.compat": NS(session_allows=AsyncMock(return_value=True)),
        }
        with patch.dict(sys.modules, modules):
            sys.modules.pop("xiaohui.participation", None)
            module = importlib.import_module("xiaohui.participation")
        self.now = 500
        self.enterContext(patch.object(module, "time", NS(monotonic=lambda: self.now)))
        self.enterContext(patch("xiaohui.social.random.random", return_value=0))
        active = {
            "enable": True,
            "method": "possibility_reply",
            "possibility_reply": 0,
            "whitelist": ["练习群"],
        }
        self.context = NS(
            get_config=lambda **_: {
                "provider_settings": {"enable": True},
                "provider_ltm_settings": {"active_reply": active},
            },
            get_current_chat_provider_id=AsyncMock(return_value="模拟"),
            llm_generate=AsyncMock(
                return_value=NS(completion_text="（轻轻点头）我倒想听听你喜欢哪一段。")
            ),
        )
        self.social = module.Participation(
            self.context,
            {
                "smart_participation": True,
                "chime_provider_id": "模拟",
                "planner_mode": "local",
                "observation_rate": 70,
                "initiative": 60,
            },
        )
        self.addCleanup(self.social.close)

    def receive(self, words, *parts, sender="甲", quote="", mid="", wake=False):
        extra = {}
        event = NS(
            message_str=words,
            message_obj=NS(message_id=mid),
            unified_msg_origin="练习群",
            get_group_id=lambda: "练习群",
            get_messages=lambda: [self.comp.Plain(text=words), *parts],
            get_sender_id=lambda: sender,
            get_self_id=lambda: "小绘",
            is_at_or_wake_command=wake,
            should_call_llm=Mock(),
            is_stopped=lambda: False,
            get_result=lambda: None,
            get_extra=extra.get,
            set_extra=extra.__setitem__,
        )
        self.social.begin(event, quote)
        return event

    async def draft(self, event):
        d = event.get_extra("_xh_decision")
        self.assertGreater(d.delay, 0)
        event.set_extra("_xh_decision", replace(d, delay=0.001))
        return await self.social.reply(event)

    async def test_redelivery_leaves_original_candidate_intact(self):
        first = self.receive("你们看吗", mid="一")
        self.now += 1
        retry = self.receive("你们看吗", mid="一")
        self.assertEqual(retry.get_extra("_xh_decision").reason, "duplicate")
        self.assertFalse(first.get_extra("_xh_gate").is_set())
        self.assertFalse(await self.social.reply(retry))
        second = self.receive("你们看吗", mid="二")
        self.assertTrue(first.get_extra("_xh_gate").is_set())
        self.assertTrue(await self.draft(second))
        self.assertEqual(second.get_extra("_xh_review_prompt").count("你们看吗"), 2)
        self.context.llm_generate.assert_awaited_once()

    async def test_supplement_keeps_actual_turns_and_review_data(self):
        old = self.receive("你们看吗", mid="一")
        self.now += 6
        event = self.receive("这玩意我不看", mid="二")
        self.social.begin(event, "")
        self.assertTrue(old.get_extra("_xh_gate").is_set())
        self.assertEqual(await self.draft(event), "我倒想听听你喜欢哪一段。")
        self.context.llm_generate.assert_awaited_once()
        sent = self.context.llm_generate.await_args.kwargs
        self.assertEqual(sent["prompt"], "群友1：你们看吗\n群友1：这玩意我不看")
        self.assertEqual(event.get_extra("_xh_review_prompt"), sent["prompt"])
        self.assertEqual(event.get_extra("_xh_review_system"), sent["system_prompt"])
        self.assertEqual(event.get_extra("_xh_review_angle"), ANGLES["react"])
        self.assertIn(ANGLES["react"], sent["system_prompt"])
        self.assertNotIn("新角度", sent["system_prompt"])
        self.assertIn("SKIP", sent["system_prompt"])
        self.assertEqual(
            event.get_extra("_xh_review_draft"),
            self.context.llm_generate.return_value.completion_text,
        )
        self.assertFalse(sent["persist"])

    async def test_quote_laughter_and_contiguous_followup(self):
        source = self.receive("你看《白银之城》预告了吗", sender="乙", mid="一")
        self.now += 2
        other = self.receive(
            "能看的水平", self.comp.Reply(sender_id="乙", id="一"), mid="二"
        )
        self.assertTrue(source.get_extra("_xh_gate").is_set())
        self.assertFalse(await self.social.reply(other))
        self.assertEqual(other.get_extra("_xh_decision").reason, "other")
        self.now += 3
        self.assertFalse(await self.social.reply(self.receive("2333")))
        self.now += 4
        reaction = self.receive("不知道怎么个神法")
        self.assertTrue(await self.draft(reaction))
        prompt = reaction.get_extra("_xh_review_prompt")
        self.assertEqual(prompt.count("《白银之城》"), 1)
        self.assertIn("引用", prompt)
        self.assertNotIn("2333", prompt)
        self.assertTrue(prompt.endswith("不知道怎么个神法"))
        self.assertEqual(reaction.get_extra("_xh_review_angle"), ANGLES["react"])

    async def test_reference_stops_at_an_opaque_turn(self):
        for is_picture in (False, True):
            self.receive(
                "是吧",
                self.comp.Reply(sender_id="乙", id="一"),
                quote="《白银之城》预告片",
            )
            if is_picture:
                image = self.receive("", self.comp.Image())
                self.social.observe_image(image, "")
            else:
                self.receive("/帮助")
            self.now += 4
            e = self.receive("不知道怎么个神法")
            self.assertFalse(await self.social.reply(e))
            self.assertEqual(e.get_extra("_xh_decision").reason, "no_context")
        self.context.llm_generate.assert_not_called()

    async def test_other_wake_is_ignored_but_explicit_invitation_wins(self):
        ref = self.comp.Reply(sender_id="乙", id="一")
        other = self.receive("怎么报名？", ref, quote="《寻星之旅》放映会", wake=True)
        self.assertFalse(await self.social.reply(other))
        self.assertEqual(other.get_extra("_xh_decision").reason, "other")
        other.should_call_llm.assert_called_once_with(True)
        reply = self.receive("那你什么时候到？")
        self.assertFalse(await self.social.reply(reply))
        self.assertEqual(reply.get_extra("_xh_decision").reason, "other")
        room = self.social.rooms["练习群"]
        self.assertFalse(room.lines[-1].visible)
        invited = self.receive("怎么报名？", ref, self.comp.At(qq="小绘"), wake=True)
        self.assertTrue(invited.get_extra("_xh_invited"))
        self.assertEqual(invited.get_extra("_xh_decision").action, "direct")
        invited.should_call_llm.assert_not_called()
        self.context.llm_generate.assert_not_called()

    async def test_new_topic_has_no_bot_echo_in_prompt(self):
        self.receive("今晚一起观星吗")
        stale = "我去屋顶等你呀。"
        self.social.sent("练习群", stale)
        self.now += 65
        event = self.receive("大家晚饭吃什么呢")
        self.context.llm_generate.return_value.completion_text = stale
        self.assertFalse(await self.draft(event))
        self.assertNotIn(stale, event.get_extra("_xh_review_prompt"))
        self.assertNotIn("一起观星", event.get_extra("_xh_review_prompt"))
        self.assertEqual(event.get_extra("_xh_review_skip"), "echo")
        self.now += 1800
        event = self.receive("有人去看流星雨吗")
        self.context.llm_generate.return_value.completion_text = "SKIP"
        self.assertFalse(await self.draft(event))
        self.assertNotIn(stale, event.get_extra("_xh_review_prompt"))
        self.assertEqual(event.get_extra("_xh_review_draft"), "SKIP")
        self.assertEqual(event.get_extra("_xh_review_skip"), "skip")

    async def test_image_keeps_previous_words_and_clarification_in_one_draft(self):
        self.social.initiative = .95
        self.social.planner.mode = "llm"
        self.social.planner.provider = "judge"
        first = self.receive("赢了请奶茶", mid="bet")
        self.now += 3
        photo = self.receive("", self.comp.Image(), mid="result")
        self.social.observe_image(photo, "游戏结算截图，比分13比12，显示胜利")
        self.assertEqual(photo.get_extra("_xh_decision").reason, "attached")
        self.now += 20
        self.receive("其实这是对面发的", mid="clarify")
        self.context.llm_generate.side_effect = [
            NS(completion_text='{"action":"care","related":[1],"situation":"对面赢了","view":"opponent"}'),
            NS(completion_text="就差一分呀……可惜了。"),
            NS(completion_text="send"),
        ]
        self.assertTrue(await self.draft(first))
        self.assertEqual(self.context.llm_generate.await_count, 3)
        for call in self.context.llm_generate.await_args_list:
            prompt = call.kwargs["prompt"]
            self.assertIn("赢了请奶茶", prompt)
            self.assertIn("13比12", prompt)
            self.assertIn("其实这是对面发的", prompt)
        self.assertIn("对手一方", first.get_extra("_xh_review_prompt"))
        self.assertEqual(first.get_extra("_xh_quote_target"), "result")
        self.assertEqual(len(self.social.rooms["练习群"].attempts), 1)

    async def test_image_context_uses_only_relevant_public_and_same_room_evidence(self):
        self.social.initiative = .95
        self.social.planner.mode = "llm"
        self.social.planner.provider = "judge"
        directory = self.enterContext(tempfile.TemporaryDirectory())
        store = self.social.memory = GroupMemoryStore(Path(directory) / "memory.sqlite3")
        for room, sender, fact in (
            ("练习群", "甲", "换了显卡"),
            ("练习群", "乙", "显卡烧了"),
            ("别的群", "甲", "借了显卡"),
        ):
            store.record_message(room, sender, "姓名", fact)
            batch = store.fetch_unsummarized_batch(room)
            store.commit_digest(
                room, batch[-1]["id"], 1, "前天测了显卡。明年想去旅游。",
                [{"sender_id": sender, "nickname": "姓名", "note": note} for note in (fact, "喜欢橙子")],
            )
        self.receive("不该看到的私人话", self.comp.At(qq="乙"), mid="direct")
        self.now += 2
        self.receive("显卡换过了", mid="gpu")
        self.now += 3
        self.receive("准备上车", sender="乙", mid="other")
        image = self.receive("", self.comp.Image(), mid="pic")
        self.social.observe_image(image, "显卡占用截图，内存百分之九十八")
        self.context.llm_generate.side_effect = [
            NS(completion_text='{"action":"react","related":[1],"situation":"正在排查显存"}'),
            NS(completion_text="好险，显卡差点就背锅了。"),
            NS(completion_text="send"),
        ]
        self.assertTrue(await self.draft(image))
        prompt = image.get_extra("_xh_review_prompt")
        self.assertEqual(image.get_extra("_xh_picture_reason"), "正在排查显存")
        self.assertNotIn("正在排查显存", prompt)
        for value in ("换了显卡", "前天测了显卡", "显卡换过了"):
            self.assertIn(value, prompt)
        for value in ("显卡烧了", "借了显卡", "喜欢橙子", "旅游", "私人话", "准备上车", "姓名"):
            self.assertNotIn(value, prompt)

    async def test_clarification_during_picture_judgment_overrides_the_guess(self):
        self.social.initiative = .95
        self.social.planner.mode = "llm"
        self.social.planner.provider = "judge"
        photo = self.receive("", self.comp.Image(), mid="image")
        self.social.observe_image(photo, "截图上显示胜利")

        async def generate(**kw):
            if kw["chat_provider_id"] != "judge":
                self.assertIn("这个是对手的", kw["prompt"])
                self.assertNotIn("群友赢了", kw["prompt"])
                return NS(completion_text="好可惜，差这么一点。")
            if "草稿" in kw["prompt"]:
                return NS(completion_text="send")
            self.receive("这个是对手的", mid="fix")
            return NS(completion_text='{"action":"react","related":[],"situation":"群友赢了"}')

        self.context.llm_generate.side_effect = generate
        self.assertTrue(await self.draft(photo))
        self.assertEqual(self.context.llm_generate.await_count, 3)

    async def test_late_caption_joins_the_authors_following_question(self):
        image = self.receive("", self.comp.Image(), mid="game")
        self.now += 2
        question = self.receive("这张是对手视角，你们看出来了吗？", mid="hint")
        gate = question.get_extra("_xh_gate")
        self.assertTrue(gate.caption_pending)
        self.social.observe_image(image, "游戏结算显示胜利")
        self.assertFalse(gate.caption_pending)
        self.assertTrue(await self.draft(question))
        prompt = question.get_extra("_xh_review_prompt")
        self.assertIn("游戏结算显示胜利", prompt)
        self.assertIn("这张是对手视角", prompt)
        self.assertEqual(question.get_extra("_xh_quote_target"), "game")
        self.context.llm_generate.assert_awaited_once()

    async def test_serial_photos_keep_chat_order_when_captions_arrive_backwards(self):
        self.social.initiative = .95
        before = self.receive("", self.comp.Image(), mid="before")
        self.now += 2
        after = self.receive("第二根网线", self.comp.Image(), mid="after")
        self.social.observe_image(after, "上传96兆")
        self.social.observe_image(before, "上传20兆")
        self.assertEqual(before.get_extra("_xh_decision").reason, "attached")
        self.assertTrue(await self.draft(after))
        prompt = after.get_extra("_xh_review_prompt")
        self.assertLess(prompt.index("上传20兆"), prompt.index("上传96兆"))
        self.assertEqual(prompt.count("上传96兆"), 1)
        self.context.llm_generate.assert_awaited_once()

    async def test_picture_review_rejects_reversed_result_and_keeps_draft(self):
        self.social.initiative = .95
        self.social.planner.mode = "llm"
        self.social.planner.provider = "judge"
        self.receive("这是对手视角", mid="view")
        event = self.receive("", self.comp.Image(), mid="screen")
        self.social.observe_image(event, "结算截图显示胜利")
        self.context.llm_generate.side_effect = [
            NS(completion_text='{"action":"care","related":[1],"view":"opponent"}'),
            NS(completion_text="恭喜你赢啦！"),
            NS(completion_text="pass"),
        ]
        self.assertFalse(await self.draft(event))
        self.assertEqual(event.get_extra("_xh_review_skip"), "picture_pass")
        self.assertEqual(event.get_extra("_xh_review_draft"), "恭喜你赢啦！")
        self.assertIn("这是对手视角", self.context.llm_generate.await_args.kwargs["prompt"])

    async def test_bare_photo_is_not_an_urgent_cry_for_help(self):
        event = self.receive("", self.comp.Image())
        self.social.observe_image(event, "截图里的人说好累，怎么办？")
        d = event.get_extra("_xh_decision")
        self.assertEqual(d.action, "share")
        self.assertLess(d.score, 0.49)
        self.assertFalse(await self.draft(event))
        self.assertEqual(event.get_extra("_xh_review_skip"), "pass")
        self.context.llm_generate.assert_not_called()
        self.now += 6
        comment = self.receive("这台词怎么翻？")
        self.assertTrue(await self.draft(comment))
        self.assertIn("【图注】截图里的人", comment.get_extra("_xh_review_prompt"))

    async def test_multiple_native_images_preserve_boundaries_and_slashes(self):
        event = self.receive("哪一场更早？", self.comp.Image(), self.comp.Image())
        event.set_extra("_group_context_record_id", "本条")
        native = NS(
            _record_ids={"练习群": ["本条"]},
            raw_records={
                "练习群": ["[Image: 甲场 / 上午十点] [Image: 乙场 / 中午十二点]"]
            },
        )
        self.context.get_registered_star = lambda _: NS(
            star_cls=NS(group_chat_context=native)
        )
        self.social.observe_image(event, group_caption(self.context, event))
        self.assertTrue(await self.draft(event))
        prompt = event.get_extra("_xh_review_prompt")
        self.assertIn("【图注1】甲场 / 上午十点", prompt)
        self.assertIn("【图注2】乙场 / 中午十二点", prompt)

    async def test_character_cue_stays_on_topic_and_cools_down(self):
        night = self.receive("你们也喜欢看流星雨吗？")
        self.assertTrue(await self.draft(night))
        self.assertIn("屋顶观星", night.get_extra("_xh_review_system"))
        self.social.sent("练习群", "我也喜欢在屋顶观星。")
        self.now += 735
        second = self.receive("有谁见过绿色的流星？")
        self.assertTrue(await self.draft(second))
        self.assertNotIn("屋顶观星", second.get_extra("_xh_review_system"))

    async def test_cancelled_draft_is_available_for_review(self):
        event = self.receive("想去看海，怎么走？")

        async def generate(**kwargs):
            self.assertEqual(event.get_extra("_xh_review_prompt"), kwargs["prompt"])
            self.assertEqual(
                event.get_extra("_xh_review_system"), kwargs["system_prompt"]
            )
            self.assertEqual(event.get_extra("_xh_review_angle"), ANGLES["help"])
            self.receive("小绘先别说话", wake=True, sender="乙")
            return NS(completion_text="先看下末班车几点呀。")

        self.context.llm_generate.side_effect = generate
        self.assertFalse(await self.draft(event))
        self.assertTrue(event.get_extra("_xh_gate").is_set())
        self.assertEqual(event.get_extra("_xh_review_draft"), "先看下末班车几点呀。")

    async def test_no_search_available(self):
        event = self.receive("帮我查一下今天的票价", wake=True)
        req = NS(func_tool=None, extra_user_content_parts=[])
        runner = AsyncMock()
        note = await prepare_search(
            None, event, req, decide(event.message_str), Counter(), runner=runner
        )
        runner.assert_not_called()
        self.assertIn("未能核实", note)
        self.assertIn("地球上的新变化", note)
        self.assertNotIn("没有可用的搜索工具", note)
        self.assertNotIn("搜到", note)
        self.assertNotIn("已经尝试检索", note)
        self.assertFalse(req.extra_user_content_parts)
