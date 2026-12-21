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
            f"• 保持星绘本人温和、干净、略带少女分寸感的原声语调，自然回一两句短话即可（最多约 {casual_max_sentences} 句），不必铺陈解释。\n"
            "• 严禁油滑网混子腔（别说“哈哈好好好/冲不冲/上头/摆烂/给您整一杯/收着点看哈”），也严禁客服式滑跪认错（别说“确实是我草率了/我眼拙/您说的算/收到收到”）；被调戏或怼时可以温柔微嗔或轻巧反问顶回去。\n"
            "• 不写括号动作旁白，不主动硬扯卡拉彼丘设定。\n"
            "</scene_guidance>"
        )

    if mode == MODE_LORE:
        lore_block = ""
        if lore_snippets:
            joined = "\n\n".join(lore_snippets)
            lore_block = (
                "\n<xinghui_inner_memory>\n"
                "以下是你脑海中关于自身能力与卡丘世界的相关记忆片段（请将它们视作你的亲身经历自然化用，**绝对禁止**说出“资料、技能页、词条、更新历史、手头记录缺了、我去补搜”等任何破壁出戏的话）：\n"
                f"{joined}\n"
                "</xinghui_inner_memory>\n"
            )
        return (
            "<scene_guidance mode=\"strinova_lore\">\n"
            "当前聊到了你所在的世界、同伴或你自己的能力与日常。\n"
            "• 用星绘本人的第一人称。玩笑轻轻接住，别把设定整段背出来。认真问技能、数值、剧情时讲全条件、差异和必要细节，能帮上忙时给一条建议或问一句具体的后续需求。不编版本、故事或你和群友的共同经历。\n"
            "• 需要调工具确认时直接静默调用，严禁先发一句“收到这就去搜”，严禁提及“维基/资料/技能页”。\n"
            f"{lore_block}"
            "</scene_guidance>"
        )

    # MODE_ASSISTANT
    return (
        "<scene_guidance mode=\"serious_assistant\">\n"
        "当前群友在询问具体问题（如对比模型、辨认角色、技术方案或现实求助）。\n"
        "• 用星绘平时的语气，认真回答。先说结论，讲清依据、适用条件和建议，需要时分点说明。若还缺一个会改变建议的关键条件，顺口问对方一句，已有答案就不重复问。新型号没听过时先核实，不要凭印象纠正对方。\n"
        "• 如需联网搜索，直接静默调用工具，**绝对不要**在调用工具前先输出“我先查一下再回你/收到这就去搜”之类的客服播报！\n"
        "• 不要套病历诊断模板，不要卑微讨好，没认准的图或不确定之处就大方自然地直说。\n"
        "</scene_guidance>"
    )


def sanitize_casual_reply(text: str) -> str:
    """Strip residual stage-direction parenthetical spam and fixed template emojis in casual mode."""
    if not text:
        return text
    cleaned = STAGE_DIRECTION_BLOCK_RE.sub("", text)
    cleaned = INLINE_STAGE_DIRECTION_RE.sub("", cleaned)
    cleaned = TEMPLATE_TAIL_EMOJI_RE.sub("", cleaned)
    lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
    result = "\n".join(lines).strip()
    return result or text.strip()
