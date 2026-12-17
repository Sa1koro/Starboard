# 安装、配置与日常使用

[项目首页](../README.md) · [架构设计](architecture.md) · [测评与模型对比](evaluation.md) · [Wiki 知识库维护](../wiki/README.md)

## 第一次安装

建议先在一个人少的测试群里跑通，再放到正式群。环境需要 **AstrBot 4.29.4 或更高版本**、已配置好的消息平台适配器，以及你自己可用的聊天模型提供商。

1. **打包或源码挂载**：在仓库根目录执行 `python tools/package_plugin.py`，把生成的 `dist/astrbot_plugin_xiaohui_core-v0.4.2.zip` 上传到 AstrBot 插件管理即可。安装包已经自带设定库、人格模板和识图提示词，运行不需要安装任何额外爬虫依赖。如果习惯直接挂源码目录，可以把仓库放进 AstrBot 的 `data/plugins/astrbot_plugin_xiaohui_core/`（确认第一层直接有 `main.py` 和 `metadata.yaml`），同一实例不要同时装两份。
2. **先想好群聊数据范围**：`enable_group_memory` 默认是开启的。如果暂时不想在某个群里落盘群友发言和印象，先在受控环境装好并关闭群记忆，再把机器人拉进正式群。框架本身的群聊感知、聊天历史和被动识图开关也需要一并检查。
3. **导入星绘人格**：打开 [persona.json](../persona.json)，在 AstrBot 人格管理中新建或更新同名人格，把 `system_prompt` 原文贴进去，**保持预设对话 `begin_dialogs` 为空**（v0.3.0 起所有语气示例都已经改写进系统提示词里，避免模型把旧示例当成刚聊过的话）。然后给目标群聊选好人格和聊天模型；如果旧会话单独指定过人格，记得手动切一下。
4. **选好聊天模型**：填你自己的提供商 ID（后台看到的完整 `source/model` 形式）。如果希望插件能自动调用 `search_strinova_wiki`、`recall_group_memory` 或 `anysearch_search`，要选支持工具调用的模型。插件不会替你配置密钥或自动切换付费降级链。
5. **快速冒烟测试**：在测试群发 `/xh_status`，确认设定库显示 `2,090` 条片段；接着依次 @ 小绘试三句不同类型的话：
   - 日常闲聊：「上号！」→ 应该 1–2 句短答，没有括号舞台腔；
   - 卡丘设定：「守护星芒三个觉醒分别有什么效果？」→ 应该切进 `lore` 讲清一觉持续回甲且覆盖被动、二觉破甲单向闪、三觉即时回 35 点实甲；
   - 严肃提问：「认真问一下，Docker 和 Podman 平时自建服务主要差在哪？」→ 应该切进 `assistant` 认真分点回答，不再硬扯游戏类比。

## 从 AstrBot 4.29 升到 4.30

如果 v0.4.1 在插件列表里显示找不到 `session_llm_manager`，请用 v0.4.2 的 ZIP 原位更新。保留原插件 ID 和运行数据目录，已有群记忆可以继续使用。先检查后台的加载失败列表，再到测试会话发 `/xh_status`，核对版本和设定库条数。

4.30 将会话开关并入配置。某个群不响应时，检查该会话的模型开关、黑名单和插件范围。使用预查还要确认该群允许 AnySearch 且工具已启用。升级包不会修改模型或替你开通搜索。

## 三态路由怎么用、怎么调

默认 `enable_auto_router` 是开启的，大部分时候不用手动管它：

- **日常水群（`casual`）**：自动压短回复并清理括号动作旁白。如果觉得 2 句还是偏长或偏短，可以调 `casual_max_sentences`（它只给模型做句数提示，不会暴力截断正文）；如果偏好保留动作描写，可以把 `strip_stage_directions_in_casual` 关掉。
- **卡丘设定（`lore`）**：只要提到卡拉彼丘角色、技能或世界观实体就会自动触发本地检索并注入最多 `lore_top_k` 条片段；如果想强行触发，也可以在句首加 `卡丘设定` 或 `查设定`。
- **全能星绘助手（`assistant`）**：遇到技术词、对比排障、较长提问会自动切入。遇到短句子没命中关键词但又想让她正经展开讲时，直接在句首加上 `认真问`、`正经问`、`详细说` 或 `/ask ` 即可强制切入；反过来想让她只顺嘴闲聊一句，句首加 `闲聊`。
- **临时锁定模式**：管理员可以用 `/xh_mode casual`、`/xh_mode lore`、`/xh_mode assistant` 临时锁死当前会话的回复风格，调完用 `/xh_mode auto` 恢复（插件重载后也会自动恢复为 `auto`）。注意 `/xh_mode` 只控制表达模式，不影响发言时机和检索开关。

## 群聊参与设置

如果希望群友喊一句「小绘呢」就能收到回应、聊完后同一个人可以在短时间内免 @ 追问，或者冷场时偶尔搭一句话，需要同时把下面几项配齐：

| 设置位置 | 字段 | 建议配置 |
|---|---|---|
| AstrBot 目标配置 | `provider_settings.enable` | `true` |
| AstrBot 群聊感知 | `provider_ltm_settings.group_icl_enable` | `true`（用来收集近期群聊上下文） |
| AstrBot 主动回复 | `active_reply.enable` | `true` |
| 同上 | `active_reply.method` | `possibility_reply` |
| 同上 | `active_reply.possibility_reply` | `0`（把发言时机完全交给插件，避免两套逻辑撞车） |
| 同上 | `active_reply.whitelist` | 明确填写允许的群号字符串或完整 UMO，留空时插件不会主动参与 |
| 插件配置 | `smart_participation` | `true` |
| 插件配置 | `chime_provider_id` | 填当前会话主模型的完整提供商 ID，必须与实际选中的一致 |
| AstrBot 当前会话 | 会话、LLM 与本插件 | 全部启用；免 @ 续聊还要求 `provider_settings.wake_prefix` 留空 |

说明：`active_reply` 在 `provider_ltm_settings` 下面。如果原生 `possibility_reply` 大于 0，插件会自动退出智能参与防止双发刷屏。如果只想用「想念点名秒回 + 同人免 @ 续聊」、完全不想要冷场主动插话，把 `chime_hourly_limit` 设为 `0` 即可，但依然要填好 `chime_provider_id`。

### 群里怎么验收

- **想念点名**：在白名单群里发「小绘呢」或「好久不见小绘说话了」，应当直接回一句本地星绘问候（不消耗意图模型，重复触发间隔 45 秒）。
- **免 @ 续聊**：先 @ 小绘问一句，等她回完后，同一个人 90 秒内直接追问「然后呢」或「你刚才说的是什么意思」，应自动接回原会话（默认最多连回 2 轮）。
- **防误接检查**：换另一个群友接话、原发言人只回「谢谢」「哈哈」、或者转去 @ 别人，都不应该触发续聊；中间夹一张他人的纯表情图或短笑声则可以正常忽略。
- **冷场撤销检查**：群友甲说下班好累，群友乙紧接着回他一句，小绘原先排队的冷场候选应该被直接取消（冷场触发本身带随机抽样，单条消息没回复属于正常现象）。

## 模型分工与群聊识图

如果主模型语感很好但价格偏贵（或者不支持视觉），最省心的做法是把「主对话」「后台摘要」「群聊识图」拆开配：

- **主对话与冷场搭话**：沿用 AstrBot 当前会话主模型（冷场需与 `chime_provider_id` 一致）。
- **后台群聊摘要**：在插件里填 `summary_provider_id`，指向便宜且稳定的轻量模型（例如实测中我们用低成本国模跑摘要）。
- **群聊看图（纯文本主模型 + 低成本视觉模型做图注）**：
  1. 在 AstrBot 里把主模型能力设为仅文本（按需保留工具调用），同时把 `provider_settings.default_image_caption_provider_id` 和 `provider_ltm_settings.image_caption_provider_id` 设为具备视觉能力的低成本模型 ID。
  2. 开启 `provider_ltm_settings.image_caption` 与群聊感知。在 AstrBot 4.29.4 下可以把 [caption_prompt.txt](../caption_prompt.txt) 贴到 `provider_settings.image_caption_prompt`，避免图注过短丢掉报错原文、角色配饰或关键数字。
  3. 在插件里开启 `caption_only`，并建议同时开启 AstrBot 的 `agent_runner.config.misc.sanitize_context_by_modalities`。
  4. 找一张无隐私信息的测试图，发完后再引用它提问，通过 `/xh_status` 检查收到的图片数、图注获取数和补图计数。

如果主模型本身带视觉能力且希望它直接看原图，关闭 `caption_only` 即可。注意框架被动识图与用户直接发图提问属于不同路径，同一张图可能被处理两次，且即使群里没人 @ 机器人，被动识图也会产生视觉模型费用。

## 按需联网检索

卡拉彼丘设定检索全部在本地 SQLite 完成，不花外网和嵌入费用。如果要让小绘在回答模型对比、价格、新闻等时效问题时先联网查证：

1. 安装并启用 [AnySearch 插件](https://github.com/AgIzT/astrbot_plugin_anysearch)，确认当前会话、人格和工具权限允许调用 `anysearch_search`。
2. 在本插件里开启 `enable_anysearch`。建议先用 `/anysearch Qwen4-35B-A3B 官方模型卡` 确认外部搜索本身畅通，再 @ 小绘问同类问题并看 `/xh_status` 的预查计数。
3. 启用后，插件遇到公开时效问题会自动预查一次，保留最多 4 条结果、压缩至约 2,700 字符作为当轮临时材料，并屏蔽同轮其他重复通用搜索工具。如果只想走 AnySearch，请顺手核对框架自带搜索和提供商原生搜索开关，免得多条链路同时计费。
4. 遇到 403、超时或查不到有效信息时，插件会记录未命中并提醒模型直说无法核实，不会偷偷改调收费搜索。如果不想这轮联网，句里带「别搜」「只根据我贴的内容」即可跳过外搜。

## 常用命令

| 命令 | 说明 |
|---|---|
| `/xh_status` | 查看当前会话状态、三态路由累计分布（插件实例总计）、设定库条数、预查与图片计数、免 @ 续聊计数及最终回复 token 样本 |
| `/xh_digest` | 查看本群最近最多 5 段滚动摘要和 8 位群友印象（注意该命令默认未加管理员限制，启用前确认群内可见范围） |
| `/xh_mode auto` | 管理员恢复当前会话的三态自动路由 |
| `/xh_mode casual` | 管理员临时锁定日常水群短答 |
| `/xh_mode lore` | 管理员临时锁定卡丘设定态 |
| `/xh_mode assistant` | 管理员临时锁定全能星绘助手态 |

## 插件配置参考

所有配置键和默认值以 [_conf_schema.json](../_conf_schema.json) 为准，安装包不包含任何个人群号、成员档案或模型 ID。

| 配置项 | 默认值 | 说明 |
|---|---|---|
| `smart_participation` | `false` | 开启白名单群察言观色、想念点名秒回与免 @ 续聊 |
| `followup_seconds` | `90` | 回复后允许同人免 @ 追问的秒数，最大 180，设 0 关闭 |
| `followup_turns` | `2` | 一次明确唤醒后最多连续免 @ 追问的轮数，最大 3，设 0 关闭 |
| `chime_provider_id` | 空 | 允许冷场搭话和免 @ 续聊的模型 ID，必须与当前主模型一致；留空仅保留本地点名问候 |
| `chime_cooldown_seconds` | `720` | 单群两次冷场生成之间的最短间隔秒数（最低 300） |
| `chime_hourly_limit` | `2` | 单群每滚动小时最多尝试冷场生成的次数（失败/跳过也计入），设 0 关闭 |
| `enable_auto_router` | `true` | 三态自动意图路由与公开资料预查的总入口，关闭后预查也会跳过 |
| `casual_max_sentences` | `2` | 日常水群模式的建议句数上限（不硬截断正文） |
| `strip_stage_directions_in_casual` | `true` | 在日常水群模式下自动剥离句首/行内括号舞台腔与固定尾巴表情 |
| `enable_lore_pre_inject` | `true` | 命中卡拉彼丘角色或专有名词时自动毫秒级前置注入离线设定片段 |
| `lore_top_k` | `4` | 单轮自动前置注入的设定片段上限（最少 1 条） |
| `enable_group_memory` | `true` | 开启三层群聊记忆、异步滚动摘要、图片缓存与上下文压缩 |
| `hot_window_messages` | `25` | 保留原生群聊上下文中最新的鲜活消息条数（最少 5 条） |
| `digest_batch_size` | `40` | 触发后台异步摘要与成员印象更新的累积消息条数（最少 15 条） |
| `max_rolling_digests` | `5` | 注入提示词的近期滚动摘要段数上限（最少 1 段） |
| `max_image_caption_chars` | `160` | 近期群消息中单条图注折叠保留的目标字数（最少 40 字符） |
| `summary_provider_id` | 空 | 后台群聊摘要与成员印象提取使用的模型 ID，留空则沿用当前会话模型 |
| `caption_only` | `false` | 群聊追图仅使用已有图注，不再把缓存原图送给主模型 |
| `enable_anysearch` | `false` | 开启公开时效问题预查（调用已授权的 `anysearch_search`），并过滤其他通用搜索工具 |

## 数据、费用与清理

- **离线设定库**：`data/strinova_lore.sqlite3` 随包发布，检索在本地完成，零外部嵌入费用；注入到提示词中的设定片段会计入该轮主模型输入 token。
- **群记忆与隐私**：插件运行数据目录由 `StarTools.get_data_dir("astrbot_plugin_xiaohui_core")` 决定，里面的 `xiaohui_memory.sqlite3` 会保存群聊发言、昵称、发送者标识、摘要和群友印象。后台摘要会把这部分记录送给 `summary_provider_id`，主模型也会看到整理后的背景块，启用前请确保群友知情并符合模型服务条款。
- **私有预置印象（可选）**：如需为老群友预置基础印象，在**插件运行数据目录**放置 `seed_profiles.json`（JSON 数组，每项含 `umo`、`sender_id`、`nickname`、`notes`），仅补录数据库里缺失的条目。旧版若曾把该文件放在插件源码 `data/` 下，升级前记得先挪出来。
- **手动清理**：插件不会自动清空旧记录。需要重置时先停掉 AstrBot 并备份，再按需移走运行数据目录里的 `xiaohui_memory.sqlite3`（连同 `-wal` / `-shm` 文件）与 `seed_profiles.json` 后重启。注意这会清除插件管理的全部群记录；AstrBot 框架自身的聊天历史和原图文件需另行管理。
- **费用核算**：`/xh_status` 显示的是插件自上次加载以来的样本统计（总输入里已包含命中的缓存 token，且不含全部后台摘要、被动图注、中间工具轮和冷场生成），核对实际开销请以各云服务商账单为准。
