# 安装、配置与日常使用

[项目首页](../README.md) · [设计细节](architecture.md) · [知识库更新](../wiki/README.md)

## 第一次安装

建议先用一个测试群。准备 AstrBot 4.29.4 或更高版本、正常收发消息的平台适配器和已验证的聊天提供商。插件调用了若干框架内部接口，目前按 4.29.4 核对。框架升级后，先复测图注、检索和续聊。

在源码仓库根目录执行 `python tools/package_plugin.py`，将 `dist/` 下生成的 ZIP 上传到 AstrBot 插件管理。包中有插件、人格模板、识图提示词和随包数据库。运行插件无需安装抓取依赖。开发时也可以把整个仓库放到 AstrBot 的 `data/plugins/astrbot_plugin_xiaohui_core/`，确认该目录的第一层就有 `main.py` 和 `metadata.yaml`。同一实例只保留一份插件。

1. **先确认数据范围。** 默认 `enable_group_memory` 为 `true`。暂不希望记录群友发言时，先在受控环境安装，关闭群记忆，再允许目标群使用。框架自带的群聊感知、聊天历史和被动识图有各自的开关。
2. **设置角色。** 打开 [persona.json](../persona.json)，在 AstrBot 人格管理中新建或更新同名人格，复制 `system_prompt` 正文。保持预设对话 `begin_dialogs` 为空，语气示例已在提示词中标为互相独立。给 QQ 所在配置和需要的会话选择此人格。旧会话中的单独设置可能优先于默认值。
3. **选择聊天模型。** 使用你自己的提供商 ID。模型名和提供商 ID 可能不同，例如后台显示的 `source/model` 应完整复制。涉及工具调用时选支持工具的模型。插件不会添加密钥或设置模型降级链。
4. **先测基本问答。** 在目标群发送 `/xh_status`，再 @ 小绘问「守护星芒三个觉醒分别有什么效果」。此快照的状态应显示 2,090 条设定。再问一句日常问题，确认没有把上一题的机制说明带到下一题。

## 群聊参与设置

想让群友说「小绘呢」就能得到回应，或让同一个人接着追问，需要同时满足下列条件。

| 设置位置 | 字段 | 建议初值 |
|---|---|---|
| AstrBot 目标配置 | `provider_settings.enable` | `true` |
| AstrBot 群聊感知 | `provider_ltm_settings.group_icl_enable` | `true`，用于收集群聊上下文 |
| AstrBot 主动回复 | `active_reply.enable` | `true` |
| 同上 | `active_reply.method` | `possibility_reply` |
| 同上 | `active_reply.possibility_reply` | `0`，让插件决定何时开口 |
| 同上 | `active_reply.whitelist` | 明确填入允许的群号字符串或完整消息来源，留空时插件不主动参与 |
| 插件 | `smart_participation` | `true` |
| 插件 | `chime_provider_id` | 完整的当前会话主模型 ID，需与实际选中值相同 |
| AstrBot 当前会话 | 会话、LLM 和本插件 | 均启用，免 @ 续聊还要求 `provider_settings.wake_prefix` 为空 |

`active_reply` 位于 `provider_ltm_settings` 下。原生概率大于 0 时，插件会退出智能参与，防止两套机制一起发言。只希望直接问答和免 @ 续聊时，可把 `chime_hourly_limit` 设为 `0`，仍需保留 `chime_provider_id`。

### 验收顺序

- 在白名单群发「小绘呢」。本地问候无需额外的意图模型，重复点名有 45 秒间隔。
- @ 小绘问一个问题，等收到回复，再由同一个人发「然后呢」。默认窗口 90 秒，最多连续免 @ 两轮。对话通过原会话的模型和权限处理。
- 再试换人发言、只发「谢谢」、转去 @ 其他人。它们不应被当成原会话的追问。中间一张无文字的图片或一次简短笑声可以被忽略。
- 想验证冷场时机，可让某人分享下班经历，再由另一人接话。后一条消息会取消前一个候选。冷场参与包含随机抽样，单条消息没有回复属于正常情况。

## 模型与图片

主对话沿用 AstrBot 当前模型。冷场生成需匹配 `chime_provider_id`，摘要优先用 `summary_provider_id`。后台摘要与群图片描述可使用同一低成本模型，主模型可单独选择。

**让视觉模型看图，主模型只读文字**

1. 在 AstrBot 把主模型的输入能力配置为文本，按需保留工具能力。将 `provider_settings.default_image_caption_provider_id` 和 `provider_ltm_settings.image_caption_provider_id` 都填成具备视觉能力的提供商 ID。
2. 开启 `provider_ltm_settings.image_caption` 和群聊感知。在 4.29.4 中可将 [caption_prompt.txt](../caption_prompt.txt) 复制到 `provider_settings.image_caption_prompt`，让图注保留配饰、报错原文等信息。
3. 开启插件的 `caption_only`。建议同时启用 AstrBot 的 `agent_runner.config.misc.sanitize_context_by_modalities`。只设置插件开关不会自动创建图注。
4. 用无敏感信息的测试图验证。先发图，再引用它提问。通过 `/xh_status` 看收到的图片消息、取得图注和补图次数。图注失败时可重新引用原图，或检查视觉模型的错误日志。

需要主模型直接读图时，选择支持图片的模型并关闭 `caption_only`。被动识图与直接提问属于不同路径，同一图片有可能被处理两次。即使没有群内回复，被动图注也可能产生模型费用。

## 按需检索

卡丘本地检索随插件提供。要查实时资料，可安装并启用 [AnySearch 插件](https://github.com/AgIzT/astrbot_plugin_anysearch)，确认当前会话、人格和工具权限允许 `anysearch_search`，再开启 `enable_anysearch`。验证时可以先用 `/anysearch Qwen4-35B-A3B 官方模型卡`，再 @ 小绘询问相同主题并查看 `/xh_status`。这些操作会访问外部服务。

启用后，小绘对明确的公开时效问题预查一次，保留最多四条结果、约 2,700 个字符，作为当轮临时资料。上下文不明确时可能要求澄清，或让模型自行选择检索工具。需要只用 AnySearch 时，请另行检查框架自带的联网搜索和供应商原生搜索选项，防止多条收费链路并存。

- 收到 403、超时或找不到有效信息时，预查会记录未命中并提示模型说明不确定性。先检查服务授权与访问状态。
- 「别搜」「只根据我贴的内容」等表达可以关闭本轮通用检索。规则仍可能漏判。即使关闭网页搜索，聊天模型仍会处理消息。
- 先核实产品型号、版本、日期和单位。引用到某个测试分数不表示它适合所有任务。

## 命令

| 命令 | 范围与说明 |
|---|---|
| `/xh_status` | 查看当前会话状态、检索与图片计数、最终回复用量样本、设定库数量。路由累计分布为插件实例总计 |
| `/xh_digest` | 展示本群最近最多五段摘要和八位群友的印象。插件未给此命令加管理员限制，启用前请核对可见范围 |
| `/xh_mode auto` | 管理员恢复当前会话自动判断 |
| `/xh_mode casual` | 管理员临时指定日常短答 |
| `/xh_mode lore` | 管理员临时指定卡丘语气 |
| `/xh_mode assistant` | 管理员临时指定认真问答 |

模式只影响回答方式。`/xh_mode` 临时覆盖随插件重载重置。发言时机、检索和后台任务分别判断。

## 插件配置参考

默认值以 [_conf_schema.json](../_conf_schema.json) 为准。安装包不含任何实例的群号、用户资料或模型 ID。

| 配置项 | 默认值 | 作用 |
|---|---|---|
| `smart_participation` | `false` | 白名单群智能参与、点名和续聊 |
| `followup_seconds` | `90` | 每次回复后的续聊窗口，最多 180 秒，0 关闭 |
| `followup_turns` | `2` | 最多 3 轮免 @，0 关闭 |
| `chime_provider_id` | 空 | 必须与当前对话模型一致，留空会跳过冷场生成和免 @ 模型续聊 |
| `chime_cooldown_seconds` | `720` | 每群两次冷场生成之间最少等待的秒数，最低 300 |
| `chime_hourly_limit` | `2` | 滚动一小时的冷场生成尝试数，生成失败也计入 |
| `enable_auto_router` | `true` | 回复风格与按需预查共用的入口，关闭后预查也跳过 |
| `casual_max_sentences` | `2` | 日常语气建议句数，不截断模型正文 |
| `strip_stage_directions_in_casual` | `true` | 清理日常回复中的部分动作旁白和固定表情 |
| `enable_lore_pre_inject` | `true` | 识别实体并提取本地设定片段 |
| `lore_top_k` | `4` | 自动检索候选上限，最少 1 条 |
| `enable_group_memory` | `true` | 被动记录、后台摘要、图片缓存和上下文压缩 |
| `hot_window_messages` | `25` | 保留原生上下文中最新的消息，最少 5 条 |
| `digest_batch_size` | `40` | 触发摘要的未整理消息数量，最少 15 条 |
| `max_rolling_digests` | `5` | 提示词中最多使用的近期摘要数量，最少 1 段 |
| `max_image_caption_chars` | `160` | 近期消息中单条图注压缩目标，最少 40 字符 |
| `summary_provider_id` | 空 | 指定后台摘要模型，空值跟随会话模型 |
| `caption_only` | `false` | 群聊追图使用图注，过滤原始图片输入 |
| `enable_anysearch` | `false` | 公开问题预查，并过滤其他通用网页搜索工具 |

## 数据、费用与清理

- `data/strinova_lore.sqlite3` 是随包发布的游戏资料。查询本身在本地完成，注入的片段会计入后续聊天请求的输入。
- `StarTools.get_data_dir("astrbot_plugin_xiaohui_core")` 返回插件运行数据目录。`xiaohui_memory.sqlite3` 保存群消息、昵称、发送者标识、摘要和成员印象。群聊摘要可能把昵称、发送者 ID、原话和已有印象交给所选摘要服务。主模型也可能看到群聊背景。请确认群成员知情和服务条款允许。
- 需要导入自己的初始印象时，可在**运行数据目录**放置 `seed_profiles.json`。它是对象数组，每项包含 `umo`、`sender_id`、`nickname`、`notes`。只导入缺失记录。旧版放在插件源码 `data/` 下的私有文件请在升级前另存。已有数据库中的记录会保留。
- 插件不会自动清除旧数据。关停实例并备份后，按需移走记忆库、同名 `-wal` 和 `-shm` 文件及私有种子，再重启。此操作影响该插件管理的所有群。框架自身的历史、原图文件与第三方服务记录另行管理。
- `/xh_status` 的接口计数从最近一次加载算起。输入已经包含命中缓存的部分。中间工具轮、后台摘要、识图和冷场生成可能没有计入。核算费用请使用提供商账单。
