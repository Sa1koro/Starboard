"""Short-lived exchanges anchored to replies that actually reached the group."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .attention import contains, question
from .social import ANNOYED, HUSH, LAUGH, SENSITIVE, WRAP, compact, topic

CHANGE = (
    "对了",
    "另外",
    "换个话题",
    "说起来",
    "话说",
    "你们",
    "大家",
    "有人",
    "兄弟们",
    "各位",
    "群友",
    "大伙",
    "谁能",
    "有没有人",
)
CONTINUE = (
    "继续",
    "继续呢",
    "细说",
    "展开",
    "然后",
    "还有吗",
    "还有嘛",
    "再来一个",
    "再说说",
    "咋说",
    "咋了",
    "啥意思",
    "什么意思",
    "是吗",
    "是嘛",
    "怎么了",
    "哪一个",
    "哪个",
    "哪个呀",
    "怎么做",
    "怎么弄",
    "还有别的吗",
    "然后呢",
    "接着呢",
    "还有呢",
    "那呢",
    "那你呢",
    "为啥",
    "为什么",
    "怎么说",
    "展开讲讲",
    "展开说说",
    "真的吗",
    "真的假的",
    "确定吗",
    "说详细点",
    "讲具体点",
    "继续说",
    "能举个例子吗",
    "有依据吗",
    "出处呢",
    "那怎么办",
    "那咋办",
    "那怎么弄",
    "刚才那个呢",
    "她是谁",
    "这是谁",
)
DIRECTIVES = (
    "去搜",
    "搜一下",
    "搜搜",
    "帮我查",
    "查一下",
    "去查",
    "再查",
    "拿这个",
    "再看看",
    "继续讲",
    "那你去",
    "对比一下",
    "展开说",
    "展开讲",
    "给个出处",
    "别装死",
)
ANSWER = (
    "我是",
    "我想",
    "我用",
    "我选",
    "我打算",
    "我准备",
    "我这边",
    "我这里",
    "我喜欢",
    "我平时",
    "就是",
    "主要是",
    "打算",
    "准备",
    "当然是",
    "选",
    "用的",
    "拿来",
    "本地",
    "云端",
    "调API",
    "第",
    "前者",
    "后者",
    "都要",
    "都可以",
    "还没",
    "已经",
    "是的",
    "不是的",
    "可以呀",
    "刚才那",
    "还是想",
    "差不多",
    "大概",
    "其实是",
    "想让你",
)
SHORT_ANSWER = (
    "好",
    "好的",
    "行",
    "嗯",
    "嗯嗯",
    "对",
    "是的",
    "没",
    "要",
    "想",
    "不要",
    "不想要",
    "都行",
    "不行",
    "都好",
    "不对",
    "好呀",
    "好啊",
    "可以",
    "可以的",
    "不想",
    "还没有",
    "没有",
    "有",
    "对的",
    "当然",
    "肯定",
    "没吃",
    "吃了",
    "吃过了",
    "刚吃完",
    "刚下班",
    "下班了",
    "有点累",
    "没呢",
    "不行呀",
)


def is_praise(text: str) -> bool:
    s = compact(text)
    if len(s) > 48 or s.startswith(
        ("他", "她", "这人", "我朋友", "你们", "别人", "你不是")
    ):
        return False
    specific = contains(
        s,
        (
            "好猫",
            "好绘",
            "考古专家",
            "满级专家",
            "世界观专家",
            "智商终于在线",
            "懂我了",
            "好聪明",
            "好棒",
            "真棒",
            "夸夸你",
        ),
    )
    emphasis = contains(
        s,
        (
            "泪目",
            "感动",
            "终于",
            "太",
            "真",
            "小绘",
            "星绘",
            "你",
            "厉害",
            "最佳",
            "可爱",
        ),
    )
    return specific and (emphasis or len(s) <= 5)


def connection(text: str, subject: str, asked: bool) -> float:
    """How much of the previous exchange does the new line appear to rely on?"""
    s = compact(text)
    for prefix in ("所以", "可是", "但是", "不过", "那", "诶", "哎呀"):
        if s.startswith(prefix):
            s = s[len(prefix) :]
    if is_praise(text) or s.startswith(DIRECTIVES):
        return 1.0
    if s.startswith(
        ("左下角", "右下角", "左上角", "右上角", "图里", "图上", "那几行")
    ) and contains(s, ("啥", "什么", "谁", "呢", "读", "看", "哪")):
        return 1.0
    if s.startswith(
        (
            "小绘",
            "星绘",
            "我说的是",
            "我问的是",
            "我的意思",
            "我指的是",
            "我没让你",
            "我让你",
            "我嫌你",
            "我喜欢你",
            "我讨厌你",
            "我也喜欢你",
            "我也想你",
            "我不信你",
            "刚才你",
            "刚刚你",
            "不是这个意思",
            "这就完了",
            "少来这套",
        )
    ):
        return 1.0
    second = s.startswith("你")
    refers = contains(
        s,
        (
            "刚才",
            "刚刚",
            "上次",
            "上面",
            "那张",
            "这个",
            "左下角",
            "右下角",
            "左上角",
            "右上角",
            "图里",
            "再说",
            "刚说",
            "那行",
            "看错",
            "复读",
            "没听懂",
            "理解错",
            "误会",
            "没回答",
            "没回我",
            "不回我",
            "自己不会",
            "话少",
            "说的",
            "骗我",
            "喜欢我",
            "讨厌我",
            "想我",
            "忽略我",
        ),
    )
    score = 0.44 * second + 0.44 * refers + 0.24 * question(text.strip())
    if subject == "兴趣" and topic(s) == subject and question(s):
        score += 0.36
    if second and (
        s.startswith(
            (
                "你都",
                "你又",
                "你倒",
                "你还",
                "你再",
                "你别",
                "你也",
                "你真",
                "你不",
                "你自己",
                "你呢",
            )
        )
        or s.endswith("呢")
    ):
        score += 0.33
    if subject and topic(s) == subject:
        score += 0.12
    if asked and (
        s.startswith(ANSWER)
        or s in SHORT_ANSWER
        or s.rstrip("啊哦呀啦") in SHORT_ANSWER
        or re.fullmatch(r"\d{1,4}(?:元|块|g|gb|点|分钟|小时|天)", s, re.I)
    ):
        score += 0.85
    return min(1.0, score)


@dataclass
class ReplyWindow:
    sender: str
    cid: str
    opened: float
    remaining: int
    asked: bool
    subject: str
    noise: int = 0
    chime: str = ""
    reply: str = ""
    question_text: str = ""
    members: frozenset[str] = frozenset()
    turn: int = 0
    review_id: int | None = None
    questions: tuple[tuple[str, str], ...] = ()

    def includes(self, sender):
        return sender == self.sender or sender in self.members

    def context(self, sender):
        if self.questions:
            lines = [
                ("当前群友" if who == sender else "其他群友") + "问：" + text
                for who, text in self.questions
            ]
            return "\n".join([*lines, "小绘当时一起回答：" + self.reply])
        if sender == self.sender:
            return f"这位群友上一轮说：{self.question_text}\n小绘对他说：{self.reply}"
        who = "同一话题的另一位群友" if self.includes(sender) else "刚加入话题的新群友"
        return (
            f"上一轮群友说：{self.question_text}\n小绘当时回答：{self.reply}"
            f"\n现在说话的是{who}。"
        )

    def classify(
        self,
        sender: str,
        text: str,
        now: float,
        seconds: int,
        *,
        directed_elsewhere=False,
        media=False,
        allow_review=False,
        player_term=False,
    ) -> str:
        if (
            not self.sender
            or not sender
            or self.remaining <= 0
            or not 0 <= now - self.opened <= seconds
        ):
            return "stop"
        s = compact(text)
        if sender != self.sender:
            if (
                not directed_elsewhere
                and self.noise == 0
                and (not s or LAUGH.fullmatch(s))
            ):
                self.noise += 1
                return "ignore"
            return "stop"
        if (
            directed_elsewhere
            or media
            or len(text) > 160
            or text.startswith(("/", "！", "!"))
        ):
            return "stop"
        age = now - self.opened
        if not s:
            if not self.noise and age <= 30 and re.fullmatch(r"[？?]{1,3}", text.strip()):
                return "continue"
            return "stop"
        if (
            HUSH.search(s)
            or ANNOYED.search(s)
            and contains(s, ("你", "小绘", "星绘", "机器人"))
        ):
            return "quiet"
        answering = self.asked and not self.noise and age <= 60
        if answering and s in SHORT_ANSWER:
            return "continue"
        if (
            LAUGH.fullmatch(s)
            or WRAP.search(s)
            or SENSITIVE.search(text)
            or s.startswith(CHANGE)
            or contains(
                s,
                (
                    "说完了",
                    "不必了",
                    "不用了",
                    "结束话题",
                    "算啦",
                    "不要回",
                    "不理你了",
                    "别理我",
                    "“",
                    "「",
                    '"',
                ),
            )
        ):
            return "stop"
        kind = topic(s)
        if (
            kind
            and kind != self.subject
            and kind in ("技术", "装机", "其他游戏")
            and not s.startswith(DIRECTIVES)
        ):
            return "stop"
        if player_term or s in CONTINUE or s.rstrip("呀啊嘛啦哦") in CONTINUE:
            return "continue" if not self.noise else "stop"
        score = connection(text, self.subject, answering)
        if score >= 0.65:
            return "continue"
        # Short answers may contain no shared words ("原味的" after "吃哪种？").
        # Let the configured planner see both sides before deciding.
        if allow_review and not self.noise and (
            score >= 0.32
            or (age <= 60 and (answering or question(text) or 2 <= len(s) <= 28))
        ):
            return "review"
        return "stop"


_JOIN = re.compile(r"^(?:那|所以|那么)?(?:我呢|我呐|我哪|我也|我的呢|换我呢|你觉得我|你看我|你说我|你刚才|你刚刚|你说的|你怎么|小绘|星绘)")
_RETURN = re.compile(r"^(?:对了|话说|说起来)[，, ]*(?=你刚|你之前|你说的)")


def shared_words(text, anchor):
    """Match concrete details, including repeated short words like FP8."""
    def terms(raw):
        # Chinese attributes often insert 的 into a repeated detail (做梦 / 做的梦).
        raw = compact(raw).lower().replace("的", "")
        return set(re.findall(r"[a-z]+[a-z0-9]+", raw)) | set(
            re.findall(r"(?=([\u4e00-\u9fff]{2}))", raw)
        )

    common = {"什么", "你说", "你觉", "觉得", "怎么", "刚才", "那我", "我呢", "这个", "那个"}
    return (terms(text) & terms(anchor)) - common


def select_window(windows, sender, text, now, seconds, *, review, turn, player_followup=None):
    """Prefer a matching detail, then an existing participant, then recency."""
    msg = _RETURN.sub("", text)
    plain = compact(msg)
    choices = []
    for previous in reversed(windows):
        member = previous.includes(sender)
        age = now - previous.opened
        gap = turn - previous.turn - 1
        questions = " ".join(text for _, text in previous.questions) or previous.question_text
        overlap = shared_words(msg, previous.reply + " " + questions)
        if not member and (age > 60 or gap > 6 or not review):
            continue
        # No intervening topic. A new speaker still goes through the usual join review.
        player_term = bool(
            gap == 0 and player_followup and player_followup(msg, previous.context(sender))
        )
        if not member and not (
            player_term or _JOIN.match(plain) or (overlap and "你" in plain and question(msg))
        ):
            continue
        # Classify against the chosen participant, leaving the original anchor intact.
        intent = previous.classify(
            previous.sender, msg, now, seconds, allow_review=review, player_term=player_term,
        )
        if intent == "quiet" and member:
            return previous, intent
        if intent not in ("continue", "review"):
            continue
        if not member or (review and gap > 0 and not overlap and plain not in SHORT_ANSWER):
            intent = "review"
        score = (bool(overlap), member, len(overlap), previous.opened)
        choices.append((score, previous, intent))
    if not choices:
        return None, "stop"
    _, previous, intent = max(choices, key=lambda row: row[0])
    return previous, intent
