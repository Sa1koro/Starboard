"""Short, speaker-bound reply windows. No stored chat text or extra intent model."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .social import ANNOYED, HUSH, LAUGH, SENSITIVE, WRAP, compact, topic

# In particular, do not treat a plain '你' as addressing the bot in a group.
SECOND_PERSON = re.compile(
    r"^(?:(?:可是|所以|那|但|但是|可|不过|哎呀|诶|嗯|哼|明明|怎么|为什么|难道|可是你说|那就)){0,3}"
    r"(?:你(?:都不|咋不|为什么|怎么|还没|还不|倒是|刚才|刚刚|刚说|说的|前面|上面|上次说|不是说|自己说|别装|别骗|没听懂|听错|理解错|误会|又来|也太|再说|再讲|再解释|再想|没回答|能不能再|接着|继续|不喜欢我|喜不喜欢我|喜欢我|讨厌我|想我|呢|认真的|确定|觉得呢|还有呢|怎么看|真是的|骗人)|"
    r"我(?:说的是|问的是|想问的是|是说|的意思是|指的是|没让你|让你|才不信你|不信你|讨厌你|喜欢你|也喜欢你|也想你)|"
    r"(?:不是|不对|才不是)这个意思|这就完了|刚才你|刚刚你|少来这套|谁让你|你给我说清楚)"
)
CONTINUE = re.compile(
    r"^(?:然后呢|接着呢|还有呢|那呢|那你呢|为啥|为什么|怎么说|展开讲讲|展开说说|真的吗|真的假的|确定吗|说详细点|讲具体点|继续说|能举个例子吗|有依据吗|出处呢|那怎么办|那咋办|那怎么弄|那你去搜搜看|刚才那个呢|她是谁|这是谁)(?:呀|啊|嘛|呢|啦|吧|哦)*$"
)
ANSWER = re.compile(
    r"^(?:我(?:是|想|用|选|打算|准备|这边|这里|的话|要|喜欢|平时)|就是|主要是|打算|准备|当然是|选|用的|拿来|本地|云端|调API|第[一二三四五六七八九\d]|前者|后者|都要|都可以|还没|已经|是的|不是的|没有呀|没呢|可以呀|不行呀|刚才那|还是想|差不多|大概|其实是|想让你)",
    re.IGNORECASE,
)
CHANGE = re.compile(
    r"^(?:对了|另外|换个话题|说起来|话说|你们|大家|有人|兄弟们|各位|群友|大伙|谁能|有没有人)|(?:说完了|不必了|不用了|结束话题|不聊了|算啦|不要回|不理你了|别理我)"
)
BOT_WORD = re.compile(
    r"^(?:那|诶|欸|所以|可是|不过)?(?:小绘(?:精灵)?|星绘)(?:你|那|怎么|为什么|刚才|还|我|也|真|快|好|觉得|继续|再|能不能|别|不是)"
)
SOFT_ANSWER = re.compile(
    r"^(?:好[呀啊哇]|可以[呀啊哇]?|不想|还没有|没有|有呀|对的|当然|肯定|没吃|吃了|吃过了|刚吃完|刚下班|下班了|不想说|有点累|没有啦|[0-9]{1,4}(?:元|块|g|GB|点|分钟|小时|天))(?:啦|啊|呀|呢|哦)?$",
    re.IGNORECASE,
)


@dataclass
class ReplyWindow:
    sender: str
    cid: str
    opened: float
    remaining: int
    asked: bool
    subject: str
    noise: int = 0

    def classify(
        self,
        sender: str,
        text: str,
        now: float,
        seconds: int,
        *,
        directed_elsewhere=False,
        media=False,
    ) -> str:
        """Return one of ignore (minor interjection), stop, quiet, continue."""
        if (
            not self.sender
            or not sender
            or self.remaining <= 0
            or not (0 <= now - self.opened <= seconds)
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
            or not s
            or len(text) > 160
            or text.startswith(("/", "！", "!"))
        ):
            return "stop"
        if HUSH.search(s) or ANNOYED.search(s) and re.search("你|小绘|星绘|机器人", s):
            return "quiet"
        if (
            LAUGH.fullmatch(s)
            or WRAP.search(s)
            or CHANGE.search(s)
            or SENSITIVE.search(text)
        ):
            return "stop"
        if SECOND_PERSON.search(s) or BOT_WORD.search(s):
            return "continue"
        if CONTINUE.fullmatch(s):
            return "continue" if self.noise == 0 else "stop"
        if not self.asked or self.noise or now - self.opened > min(seconds, 60):
            return "stop"
        kind = topic(s)
        if kind and kind != self.subject and kind in ("技术", "装机", "其他游戏"):
            return "stop"
        if ANSWER.search(s) or SOFT_ANSWER.fullmatch(s):
            return "continue"
        return "stop"
