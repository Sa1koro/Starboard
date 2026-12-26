"""Three-mode automatic intent router and casual output sanitizer for Xiaohui (星绘)."""

from __future__ import annotations

import re

MODE_CASUAL = "casual"
MODE_LORE = "lore"
MODE_ASSISTANT = "assistant"
# What people see. The codes stay in configuration, logs and prompts.
MODE_LABELS = {MODE_CASUAL: "闲聊", MODE_LORE: "卡丘", MODE_ASSISTANT: "认真"}
MODE_CODES = {"自动": "auto", **{label: code for code, label in MODE_LABELS.items()}}

FORCE_ASSISTANT_PREFIXES = ("认真问", "正经问", "详细说", "展开讲", "严肃问", "/ask ")
FORCE_LORE_PREFIXES = ("卡丘设定", "查设定", "卡拉彼丘")
FORCE_CASUAL_PREFIXES = ("闲聊",)

CODE_OR_TECH_PATTERN = re.compile(
    r"```|`[^`]{3,}`|https?://[^\s]+\.(?:py|js|ts|go|rs|java|json|yaml|yml|toml|sh|md)\b"
    r"|(?:Traceback|Exception|Error:|status_code|docker|nginx|keepalived|k8s|k3s|podman|linux|ubuntu|windows"
    r"|python|golang|java\b|rust\b|sql|redis|mysql|postgres|api\b|sdk\b|ssl|tls|dns|ipv6|openclash|clash"
    r"|tailscale|bios|xmp|cpu|gpu|rtx|vram|显存|量化|开源|权重|benchmark|跑分|评测|模型"
    r"|qwen|deepseek|gemini|claude|gpt|kimi|minimax|glm|hy4|flash\b|moe\b|\d+b\b"
    r"|arxiv|github\.com|retargeting|udrp|wise\b|paypal)",
    re.IGNORECASE,
)

CONSTRUCTIVE_QUERY_CUES = (
    "为什么", "怎么", "如何", "请问", "帮我", "分析", "对比", "区别", "优缺点",
    "方案", "建议", "排查", "排障", "报错", "解决", "原理", "教程", "步骤",
    "配置", "选型", "推荐一下", "求推荐", "合理吗", "靠谱吗", "怎么看",
    "解释一下", "总结一下", "翻译", "写一个", "写段", "改一下",
    "哪个更", "哪个好", "哪个强", "哪款", "啥角色", "什么角色", "是谁", "哪位",
    "搜搜", "查查", "查一下", "搜一下", "去搜", "去查", "出处",
)

# High-confidence IM lookup / comparison requests that often omit a trailing question mark
DIRECT_LOOKUP_CUES = (
    "啥角色", "什么角色", "哪个角色", "是谁", "哪位", "出处",
    "搜搜", "查查", "查一下", "搜一下", "去搜", "去查", "帮我搜", "帮我查",
    "哪个更", "哪个好", "哪个强", "怎么配", "怎么选", "区别是", "什么原理",
)

# Leading parenthetical stage-direction blocks like "（轻轻眨了眨眼，把手指交叠在身前，慢慢地说）"
STAGE_DIRECTION_BLOCK_RE = re.compile(
    r"^\s*[（(][^）)\n]{2,65}(?:眼|呆毛|手指|点头|摇头|歪了歪|歪头|小声|声音|笑|探头|躺椅|冰淇淋|咖啡|腮帮|叹气|凑过去|顿了顿|认真脸|摆了摆手|挪了挪)[^）)\n]*[）)]\s*",
    re.MULTILINE,
)
INLINE_STAGE_DIRECTION_RE = re.compile(
    r"[（(][^）)\n]{2,45}(?:眨眨眼|眨了眨眼|手指交叠|声音放软|轻轻点头|轻轻摇头|发顶呆毛|挖了一勺|掰着手指|鼓着腮帮|举勺认真脸|往旁边挪)[^）)\n]*[）)]\s*"
)
TEMPLATE_TAIL_EMOJI_RE = re.compile(r"[🌿🌙🌟]+")


def classify_intent(
    text: str,
    *,
    quoted_text: str = "",
    has_lore_hit: bool = False,
    is_proactive_chime: bool = False,
    override_mode: str = "auto",
) -> str:
    """Classify the current turn into `casual`, `lore`, or `assistant`."""
    if override_mode in (MODE_CASUAL, MODE_LORE, MODE_ASSISTANT):
        return override_mode

    clean = (text or "").strip()
    combined = f"{clean}\n{quoted_text}".strip()

    for p in FORCE_ASSISTANT_PREFIXES:
        if clean.startswith(p):
            return MODE_ASSISTANT
    for p in FORCE_LORE_PREFIXES:
        if clean.startswith(p):
            return MODE_LORE
    for p in FORCE_CASUAL_PREFIXES:
        if clean.startswith(p):
            return MODE_CASUAL

    if is_proactive_chime and not has_lore_hit:
        return MODE_CASUAL

    assistant_score = 0.0
    tech_matches = len(CODE_OR_TECH_PATTERN.findall(combined))
    if tech_matches >= 2:
        assistant_score += 2.6
    elif tech_matches == 1:
        assistant_score += 1.4

    cue_hits = sum(1 for cue in CONSTRUCTIVE_QUERY_CUES if cue in clean)
    assistant_score += min(3.0, cue_hits * 1.4)

    if any(cue in clean for cue in DIRECT_LOOKUP_CUES):
        assistant_score = max(assistant_score, 2.4)

    if "？" in clean or "?" in clean:
        assistant_score += 0.8

    if len(clean) >= 90 or clean.count("\n") >= 3:
        assistant_score += 2.2
    elif len(clean) >= 45:
        assistant_score += 1.0

    if len(quoted_text) >= 120 and (cue_hits >= 1 or "?" in clean or "？" in clean or tech_matches >= 1):
        assistant_score += 1.6

    if has_lore_hit:
        if assistant_score >= 4.2 and tech_matches >= 2:
            return MODE_ASSISTANT
        return MODE_LORE

    if assistant_score >= 2.2:
        return MODE_ASSISTANT

    return MODE_CASUAL


def build_mode_directive(
    mode: str,
    *,
    lore_snippets: list[str] | None = None,
    casual_max_sentences: int = 2,
    is_proactive_chime: bool = False,
) -> str:
    """Generate natural, non-fourth-wall-breaking per-turn guidance."""
    if mode == MODE_CASUAL:
        chime_note = (
            "你只是顺嘴在群里轻轻搭一句茬，点到即止。"
            if is_proactive_chime
            else "群友正在随口闲聊、吐槽或开玩笑。"
        )
        return (
            "<scene_guidance mode=\"casual_group\">\n"
            f"{chime_note}\n"
            f"• 你是星绘。像和熟悉的朋友打字，顺着他刚说的细节回一两句短话（最多约 {casual_max_sentences} 句）。\n"
            "• 温柔，也有自己的喜好和小坚持。聊得投机就分享一点自己的想法，被逗时也可以轻轻逗回去。让情绪落在话里，省去动作旁白。\n"
            "• 对方指出前后矛盾时，先爽快改口。玩笑点到为止，别反复拿职业和招牌道具接梗，也别把打趣升级成命令或惩罚。\n"
            "</scene_guidance>"
        )

    if mode == MODE_LORE:
        lore_block = ""
        if lore_snippets:
            joined = "\n\n".join(lore_snippets)
            lore_block = (
                "\n<xinghui_inner_memory>\n"
                "挑贴题的细节用自己的话讲，分清亲历、听闻和玩家的玩笑。\n"
                f"{joined}\n"
                "</xinghui_inner_memory>\n"
            )
            if "星庇所" in joined and re.search(r"档案|记录", joined):
                lore_block += "谈到星庇所的档案，确实有缺漏时才适合说‘星庇所这份记录只写到这里’。\n"
        return (
            "<scene_guidance mode=\"strinova_lore\">\n"
            "当前聊到了你所在的世界、同伴或你自己的能力与日常。\n"
            "• 用星绘的第一人称和朋友聊。玩笑轻轻接住，认真问技能、数值、剧情时讲清条件、差异和必要细节。\n"
            "• 说到有依据的地方为止。记不清且会影响答案时，顺口说清是哪一点就好。\n"
            f"{lore_block}"
            "</scene_guidance>"
        )

    # MODE_ASSISTANT
    return (
        "<scene_guidance mode=\"serious_assistant\">\n"
        "当前群友在询问具体问题（如对比模型、辨认角色、技术方案或现实求助）。\n"
        "• 你是星绘，像坐在朋友身边一起想办法。先说你的判断，再用对方给的细节讲清依据、条件和可行的下一步。复杂时分点说。\n"
        "• 陌生的名字先按对方的写法核对。区分看得清的事实和推测，缺的条件会改变结论时再问一句。\n"
        "• 需要工具且本轮可用时静默调用。只在有实际结果时引用，直接聊问题本身。\n"
        "</scene_guidance>"
    )


def sanitize_casual_reply(text: str) -> str:
    """Strip residual stage-direction parenthetical spam and fixed template emojis in casual mode."""
    if not text or re.search(r"(?m)^\s*(?:```|~~~)", text):
        return text
    cleaned = STAGE_DIRECTION_BLOCK_RE.sub("", text)
    cleaned = INLINE_STAGE_DIRECTION_RE.sub("", cleaned)
    cleaned = TEMPLATE_TAIL_EMOJI_RE.sub("", cleaned)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    result = "\n".join(lines).strip()
    return result or text.strip()
