# 群日报设置 · 给整页点评留一点余地

[测评档案](README.md) · [第二期答卷与五模型实测](04-daily-models.md) · [Starboard 使用说明](../usage.md)

适用于 `astrbot_plugin_qq_group_daily_analysis` v6.0.4 的「群分析总结插件配置 → LLM 设置」。Starboard 的 `summary_provider_id` 管小绘的群记忆，`chime_provider_id` 管主动起草。改这两项不能给日报换模型。

## 从上到下怎样填

先用 **DeepSeek V4.1 Flash 做通用分析，Carbon 写个人称号，Hydrogen 写分批质量点评和全日锐评**。下表对应后台六个选择器的顺序。专用栏里的「清空」指移除已有选择。保留旧的 HY4 值就还会走 HY4。不同部署的 Provider ID 前缀由管理员命名，以下用模型名便于在选择器中找到相应条目。

| 后台项目 | 字段（在 `llm` 下） | 建议值 | 为什么 |
|---|---|---|---|
| LLM Provider ID（用于所有分析任务） | `llm_provider_id` | **DeepSeek V4.1 Flash** | 设一个确实可用、允许作为后备的提供商，避免默认继承正在聊天的模型 |
| 话题分析 | `topic_provider_id` | **清空，继承 DS** | 两批归纳简短，能区分断网事实和攻击猜测。如果更重视卡丘话题中的个人立场，再单测 Hydrogen |
| 用户称号分析 | `user_title_provider_id` | **Gemini 4 Carbon**，配下方 B 版 | 适合连续读十条，能写清特点，又较少句句反问。最值得单独指定的一栏 |
| 金句分析 | `golden_quote_provider_id` | **清空，继承 DS** | 本轮四句都能对回原发言人，短评干练。金句原文和旁边的解释分开验收 |
| 聊天质量分析 | `quality_provider_id` | **Gemini 4 Hydrogen** | 两批点评和结语都带一点星绘口吻。Kimi 的结尾也入选了，可以在可选且预算明确时试用 |
| 每日群漫画的画图提示词 | `drawing_prompt_provider_id` | **漫画未用时清空** | 留空继承主模型。要停止漫画调用需单独关闭漫画功能。此次没有测试漫画分镜、画图或重写 |

在这次测评的 Magpie 目录中，三个模型对应的模型名是 `workbuddy/deepseek-v4.1-flash`、`gemini-2/gemini-4-carbon`、`gemini-2/gemini-4-hydrogen`。选择 AstrBot 已启用的完整 Provider ID。Kimi 标准版当时只在源的模型列表里，测试通过单次请求指定 `workbuddy/kimi-k3.1-pro`。要在日报菜单里长期选它，先确认已在 AstrBot 注册并启用对应提供商。直接填不存在的 ID 会触发后续选择逻辑。

## 重试、等待与费用

| 后台项目 | 建议 | v6.0.4 的实际含义 |
|---|---|---|
| LLM 请求重试次数 `llm_retries` | **1** | 普通队列中同一提供商先排一次。失败率高、愿意多花一次时再调回 2。填 0 可能直接得到空队列 |
| LLM 请求重试退避基值 `llm_backoff` | **2 秒** | 只影响已有的重试排队，等待按尝试次数增长并加少量抖动 |
| LLM 请求硬超时上限 `llm_hard_timeout` | **0** | 跟随提供商超时，取不到时插件兜底 300 秒。Carbon 偏好版单次实测 102.27 秒，先检查提供商本身能否等到。把插件值调高也无法延长更短的上游超时 |
| 启用流式 LLM 调用 `enable_streaming_llm_call` | **关** | 保持本轮的非流式方式。只有提供商明确要求流式才考虑启用 |

`1` 不能保证总共只扣一次。专用提供商用尽尝试后仍可能再试主提供商。主提供商留空且没有手动覆盖时，还可能采用 AstrBot 的回退列表。提供商不可用时的选择顺序、调用失败后的重试、去掉不支持的结构约束和返回格式纠错是不同环节。成本敏感时，核对任务追踪中的实际 Provider 和调用次数。

可对照上游实现的 [Provider 选择顺序](https://github.com/SXP-Simon/astrbot_plugin_qq_group_daily_analysis/blob/ee21fec52f48f8decdfb0158ef7eb9b8ff9d3229/src/infrastructure/analysis/utils/llm_utils.py#L426-L498)、[尝试队列](https://github.com/SXP-Simon/astrbot_plugin_qq_group_daily_analysis/blob/ee21fec52f48f8decdfb0158ef7eb9b8ff9d3229/src/infrastructure/analysis/utils/llm_utils.py#L562-L595)、[超时取值](https://github.com/SXP-Simon/astrbot_plugin_qq_group_daily_analysis/blob/ee21fec52f48f8decdfb0158ef7eb9b8ff9d3229/src/infrastructure/analysis/utils/llm_utils.py#L660-L679)、[异常与回退](https://github.com/SXP-Simon/astrbot_plugin_qq_group_daily_analysis/blob/ee21fec52f48f8decdfb0158ef7eb9b8ff9d3229/src/infrastructure/analysis/utils/llm_utils.py#L948-L1078)和[结构纠错](https://github.com/SXP-Simon/astrbot_plugin_qq_group_daily_analysis/blob/ee21fec52f48f8decdfb0158ef7eb9b8ff9d3229/src/infrastructure/analysis/analyzers/base_analyzer.py#L457-L483)。

每位成员的两种点评可在[称号原文表](daily-02-titles.csv)中按 `member` 和 `model` 筛选。A 是旧模板，B 是下方的新增段落。

## 让称号沿用实测的偏好版

1. 在「分析功能」保留继承原人格 `keep_original_persona=true`、专用人格 `use_plugin_specific_persona=false`。社区使用的星绘人格在本轮得到保留。更改这两个开关也会影响其他栏目。
2. 找到**用户称号分析提示词** `prompts.user_title_analysis_prompts.user_title_prompt`，先留一份当前值。把下段插到已有的 `## 用户数据：` 前面一次。保留下面的 `${users_text}`、称号列表、JSON 字段和格式示例。仅换 Provider 不会自动启用 B 版。

```text
## 星空板的点评写法
这页是星绘写给熟人的群聊纪念册。每人挑一个真正有辨识度的事实，接一句你对这个人独有的反应。理由约 35–55 字，笑点落地就收。
可以把数字变成巧合，顺着习惯开个小玩笑，或偶尔向对方讨样东西。观星、疗愈工作、咖啡和星庇所只在能和这人的特征自然搭上时出现。也有人适合平实地讲。
比例按日常口吻表达。只根据这一日的记录，区分点击回复与实际聊天。把猜想写成猜想。MBTI 放在单独字段。写完十人后连读一遍，让每个人的开头、收尾和比喻都有区别。
```

3. 要对齐当时的实验，可用 `max_user_titles=10`，增量每批至少 100 条（`incremental_min_messages=100`）、每批 2 个话题（`incremental_topics_per_batch=2`）、2 句金句（`incremental_quotes_per_batch=2`）。用原有群名单、调度时刻和过滤规则。群聊冷清时可以少选几位，别为了凑满十个人编性格。这里是对照条件，没必要为了试称号把当前全局调度改掉。
4. 先看一份完整新周期的报告。旧批次里的话题、金句与质量笔记可能沿用昨天的模型。手动触发支持指定提供商，会影响分栏选型，还可能向真实群投递。只要比较表述，用已有输入做[隔离回放](../compare-replies.md)更容易保持材料一致。

## 再试一版时补什么

以下修订还没有做同题 A/B，建议先验证上面原样的 B。若出现把「夜间 0」写成「从不熬夜」，或把 56% 写成「全群夜间消息有一半是他发的」，再将下面三行加入称号任务。

```text
比例只描述这一位成员自己的发言。夜间指当地 00:00 至 05:59，夜间为零只说明这段没发言。表情比例与图片数量是不同数据。
用一句能由记录支持的观察开头。接下来可以逗一句、留个邀请，或把话停在那个细节。整页只挑最适合的两三个人提问。
称号里的想象是玩笑。事实、猜测、虚构的小情景要读得出分别。
```

如果用 Hydrogen 写个人版，先保留它的问句自由度。若整页看起来太像逐个点名，再试最后的问句预算。Kimi 用作结语时可把抒情留到最后一段，前面的维度点评各留一个事实。DS 的金句点评建议先确认原文所指，避免把夸张当成发生过的事。

## 批次一多，先看质量栏

插件把质量分析和最终汇总交给同一栏。启用全部文字栏目且各批都有可分析内容时，两批需要 4 次话题与金句、3 次质量、1 次称号。九批则约为 18 次话题与金句、10 次质量、1 次称号。单批质量可直接复用，实际次数还会受跳过、失败与重试影响。实现见[质量汇总](https://github.com/SXP-Simon/astrbot_plugin_qq_group_daily_analysis/blob/ee21fec52f48f8decdfb0158ef7eb9b8ff9d3229/src/infrastructure/analysis/analyzers/chat_quality_analyzer.py#L289-L398)。

把第二期两批的实际回执按栏目相加，可以看出预算落在什么地方。下表没有发起新请求。不同模型的 token 单价与积分口径不同，不能用总 token 数直接排序费用。

| 推荐组合里的部分 | 次数 | 输入（含缓存） | 输出 | 累计秒 |
|---|---:|---:|---:|---:|
| DS 两批话题和金句 | 4 | 16,477 | 4,524 | 38.72 |
| Hydrogen 两批质量和总评 | 3 | 11,633 | 9,984 | 52.30 |
| Carbon 偏好版称号 | 1 | 2,731 | 8,260 | 102.27 |
| 按回执合计 | 8 | 30,841 | 22,768 | 193.29 |

- **更在意按时出稿**　只把称号改为 Hydrogen 偏好版。该项在本轮为 28.30 秒，Carbon 为 102.27 秒。估算少等 73.97 秒，实际墙钟时间取决于并行和排队。
- **喜欢 Kimi 的收尾**　可把质量分析改为 Kimi 标准版。实测三次质量调用合计 10,182 输入、4,907 输出，102.77 秒。会增加 WorkBuddy 路径的调用，不能只当作日终写一句。
- **更在意赠金**　可以把质量栏也清空，让它继承 DS，保留一次 Carbon 称号。这样会把更多任务交给 WorkBuddy。先确认该账户的积分可用。DS 在这次总评里加过原文没有的「赔款」，要再核事实。

## 看一眼就能验收的四件事

- 追踪里是否真的出现了预期的分栏模型，尤其留意「选择失败」和「专用任务失败后改用主模型」。
- 称号提示里是否只出现一次「星空板的点评写法」，用户数据有没有实际展开。
- 读完十个人后，记下重复开头、同一收尾、问号数与没依据的断言。把「只读我自己的」和「整页读完」分别打分。
- 若图片失败，先看 HTML 成稿和文本回退。已有内容可以重新渲染时，不必重新生成整份日报。
