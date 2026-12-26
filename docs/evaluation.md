# 测评方法与回归验收

[项目首页](../README.md) · [历轮测评档案](evaluations/README.md) · [安装与使用](usage.md) · [架构设计](architecture.md)

想看实测经过，可以从[七道群聊题](evaluations/01-chat-benchmark.md)、[群聊现场](evaluations/02-field-notes.md)、[第一期盲选](evaluations/03-first-ballot.md)和[五模型日报](evaluations/04-daily-models.md)中选一篇。想直接给日报分配模型，见[群日报设置](evaluations/daily-settings.md)。本页保留工程验收和评审方法。

## 先标判断，再评语气

在[群聊审阅](usage.md#群聊审阅)中，抽取同一时段全部主动发言，再随机抽取相同数量的旁听记录，避免只对已开口的样本评分。每周把错接的情况按图文误读、引用丢失、抢答、过度解释、检索依据不足分别标记。评分前遮住模型名称，优先看触发前的材料，读到后续纠正后另记事实错误。未见后续回复单独记为未知。

| 项目 | 指标与分母 |
|---|---|
| 决策 | 在人工判定应旁听的样本中实际开口的比例，在应答样本中漏接的比例。对旁听做过抽样时按原群流量加权，或只报样本内结果 |
| 语气 | 实际回复的 1–5 分分布、同题盲选胜平负。另列撤销、搜索失败、缺图注等场景 |
| 事实 | 每条说法与输入逐项对齐，区分截图 OCR 漏读、图注转述截断、生成时擅加判断 |
| 成本 | 每条可接受回答对应的总调用量、延迟和输入输出。未上报的阶段留空 |

模型对照用[同题盲评工具](compare-replies.md)。一轮固定图注、只换起草模型，再固定起草模型换图注。日报每次冻结同一批成员统计，逐项比较同开头、同结尾和数字误读。一个批次的十条称号共享一次生成，统计置信度时按批次计。用于训练前按群、日期和引用链分开训练与留出集，不能把同一段讨论的不同写法拆到两边。

## v0.5 群聊回放

原来的七题衡量模型「开口以后怎么说」。v0.5 另外测「该不该开口」，使用模拟群事件、虚拟模型、匿名数据和随包设定库，不把生成效果当作测试结论。

| 回放 | 验收条件 |
|---|---|
| 上句回答剧情，约一分钟后原提问人称赞小绘是考古专家 | 进入原会话的短答，给一个轻巧的接梗机会；改为 @ 他人或超时均不能沿用原窗口。换人时本地判断不沿用，用判断模型时先确认，见[下一节](#v06-多人回放) |
| 引用其他群友并 @ 小绘、夜聊、再次提到夜晚 | 知道是邀请参与；能提及屋顶或冰淇淋，不连续提示同一个梗 |
| 同人补充分享、热聊中有人接话、图片描述晚到 | 合并同人补充；有人引用原消息答复则撤销；图注晚到仍按图片原来的位置接，间隔超过六条、超过 60 秒或发图人已另发新消息则放弃 |
| 引用图问点位，再发「去搜刷新机制数据进行对比」 | 搜索词带上地图和点位，排除只说数据刷新的电子表格结果；重复引用不重复调用 |
| 首图有概述、做局部 OCR、随后引用小绘上一条 | 只绑定同群正确图片，补读有上限，多图不猜，正文不同时声称图注存在和缺失 |
| 米雪儿住院、88 区天文观测点 | 不提示赛季也能把第四赛季第三位病人的原文排在前列；能找到「第二好」的出处 |

[安装包回放](../tests/test_plugin_replay.py) · [判断与统计](../tests/test_planner.py) · [图片](../tests/test_vision.py) · [联网](../tests/test_context_search.py) · [记忆](../tests/test_learning.py) · [剧情排序](../tests/test_lore_ranking.py)

```sh
python -m unittest discover -s tests -v
python tools/package_plugin.py
```

有 Pillow 时会跑动图抽帧等完整用例。真实群里请另看误插话、漏接、复读和给其他群友留下的接话时间。星空板里的「主动开口」按发送回调计，起草和模型判断都可能被放弃，不能用这两个数代替回复率。

## v0.6 多人回放

v0.6 让几个人、几个话题同时聊的时候也能续上，并且让写到一半的草稿不被无关插话打断。下面每一行都有离线用例，用模拟事件和虚拟模型，只验证接不接、接哪一段和发不发，不评语气。除了写明 [test_followup.py](../tests/test_followup.py) 的，用例都在 [test_plugin_replay.py](../tests/test_plugin_replay.py)，走的是打包以后解压出来的插件。

| 回放 | 验收条件 | 用例 |
|---|---|---|
| 两位群友分别聊推理和晚饭，第一位隔着插话追问「你怎么知道我做的梦」 | 接回推理那一段，不占主动起草次数 | `test_parallel_followups_and_new_participant` |
| 第三位群友接「那我呢」 | 带着最近的晚饭那一段去问判断模型，并说明这是新加入的群友 | 同上 |
| 几个人先后问「那我呢」 | 相同的问法不算共同话题，先看是谁在说，再看哪一段更新 | `test_repeated_join_uses_participants_and_recency_instead_of_filler`（test_followup.py） |
| 接「那我呢」时明确 @ 了别人 | 旁听 | `test_parallel_followups_and_new_participant` |
| 判断结果是旁听 | 原对话剩余轮数不变，原来的人还能接着聊 | `test_uncertain_join_while_others_chat_keeps_the_original_window` |
| 等待和起草期间有人聊别的 | 写完原来那句，引用原消息发出 | `test_fp8_keeps_original_target_through_wait_judgment_and_draft` |
| 起草期间有人先给出答案 | 复核不通过就不发，完整草稿和原因留在审阅里 | `test_answered_question_finishes_draft_before_review_veto` |
| 草稿写完、发出之前有人让她安静 | 不发，草稿仍可审阅 | `test_interrupt_after_final_text_during_review_prevents_post` |
| 图注晚到，中间隔着别人的话 | 按图片原来的位置接，提示里不带那句插话 | `test_late_caption_can_cross_an_aside_without_including_it` |
| 删掉上一轮的记录 | 续聊那条不再显示上一轮的原话 | `test_review_links_the_selected_exchange_until_it_is_deleted` |
| 两个人引用同一条回复，分别追问厂房和图纸，另一个人问晚饭 | 前两句只发起一次请求，两人都能继续免 @ 追问，晚饭单独回答 | `test_qq_two_people_questioning_one_reply_get_one_answer` |
| 等待期间重载，或首条提问没进入模型请求 | 其余提问恢复独立处理 | `test_qq_missed_request_and_shutdown_release_the_other_questions` |
| 闲聊分两条，第二条发送成功或失败 | 首条发出后才发第二条，续聊只记实际发出的内容 | `test_qq_bubbles_only_send_tail_after_first_and_remember_once` |
| 带表格、代码、链接的回复和原生分段 | 保留网址和代码缩进，表格与代码转发，原生分段时插件跳过拆句 | `test_qq_readable_markdown_and_native_segmentation` |
| 刚问完「唐猫是谁」又问「那哈基米呢」 | 冷却期内仍能接回米雪儿。追问「哈基米额度」时跳过这段续聊 | `test_immediate_player_question_continues_through_group_cooldown` |

已知的边界：本地判断不做复核。有人没有引用、直接给出答案时，它认不出问题已经解决，草稿照样会发。

## 三轮多模型选型实测

[七道题的完整记录](evaluations/01-chat-benchmark.md)保留三轮选型和旧基线。[逐题数值](benchmark.json)与[统计脚本](../tools/summarize_benchmark.py)仍在原路径。

## 逐题偏好与代表性片段

[按题查看回复和取舍](evaluations/01-chat-benchmark.md#逐题偏好与代表性片段)，包括护甲玩笑、星芒咖啡、技能问答和缺图时的表现。

## 测试条件差异、费用与模型分工结论

[早期渠道差异与费用](evaluations/01-chat-benchmark.md#测试条件差异费用与模型分工结论)和[后续群日报模型分工](evaluations/daily-settings.md)对应不同任务。前者测对话与工具，后者测按批生成的日报。

## 离线回归与测试群验收

在仓库根目录执行以下命令可离线检查，不调用付费模型。

```sh
python -m unittest discover -s tests -v
python tools/summarize_benchmark.py
```

| 覆盖范围 | 主要验证点 | 测试入口 |
|---|---|---|
| 发言时机、静默与多线话题 | 原发言人补充时重新等待、生成中途撤销、静默期仍响应点名、话题结束后不强行串联 | [test_social.py](../tests/test_social.py) |
| 免 @ 续聊 | 26 秒后无 @ 续聊、本地判断时换人不接、跨群隔离、多段对话的选择、话题切换、收尾过滤、超时失效 | [test_followup.py](../tests/test_followup.py) |
| 判断模型 | 三种判断方式、次数上限、只收固定动作、不可用时不换模型 | [test_planner.py](../tests/test_planner.py) |
| 起草的上下文 | 引用与话题边界、多张图的顺序、撤销后留下草稿、图片成稿复核 | [test_dialogue_quality.py](../tests/test_dialogue_quality.py) |
| 图片与图注 | 引用和追问时找对图、补读次数与并发、不串人、动图抽帧 | [test_vision.py](../tests/test_vision.py) |
| 检索判断与安全兜底 | 无问号价格与发布提问、显式禁搜、私密信息保护、工具超时或 403 不乱编 | [test_retrieval.py](../tests/test_retrieval.py) |
| 三态路由、设定库与记忆 | 三态切换、舞台腔清理、单字别名误命中、三觉完整句、过期改动过滤、图注压缩 | [test_xiaohui_core.py](../tests/test_xiaohui_core.py) |
| 审阅记录与面板 | 按群隔离、删除与过期、只导出人工批准的、各环节耗时与用量、筛选与翻页、扩展页权限 | [test_review.py](../tests/test_review.py)、[test_trace.py](../tests/test_trace.py)、[test_panel.py](../tests/test_panel.py) |
| AstrBot 4.29 与 4.30 | 会话开关与权限、搜索工具的执行方式、每个来源单独核对 | [test_compat.py](../tests/test_compat.py) |
| 知识库重建与发布隔离 | 离线重建逐行一致、残缺快照不覆盖旧库、私有种子与发行 ZIP 隔离、旧设置迁移、配置页与使用指南一致 | [test_release.py](../tests/test_release.py) |

2026-12-26 在 Windows 10、Python 3.12.16、SQLite 3.55.0 下回放正式版 v0.6.4。共 **331 项**，图片转换用例需要 Pillow。安装包的回放在独立解压目录里进行。真实 QQ 适配器的事件顺序、网络报错和客户端显示还要在测试群里核对。

1. **同人免 @ 续聊**：甲 @ 小绘等她回完，乙只发一张纯表情图，甲 26 秒后不加 @ 追问「你刚才说的是什么意思呀」→ 应只触发一次原会话请求，且不把乙的图串进去。
2. **防误接边界**：甲只发「谢谢」「哈哈」，或甲转去 @ 别人 → 都不应继续接话。换乙发追问时，本地判断应旁听，用判断模型时由它决定。
3. **多人穿插**：甲和小绘聊推理，乙和她聊晚饭，甲再追问推理那边的事，丙接一句「那我呢」 → 用判断模型时都应接上。到锚定巡查里看，丙那条写着「新加入的群友」，两条的「接的原话」各是各的。
4. **该撤就撤**：甲问一个没人答的问题，乙马上引用这句话给出答案 → 发 `/xh_status 详细`，「撤销」多一次，她不再补话。
5. **隔着话题接**：甲问一个问题，乙、丙聊起别的 → 小绘开口时引用甲的原话。用判断模型时，再让乙不引用、直接答出来：她不该发，草稿和原因能在「想接没接」里看到。
6. **多图与追图**：分开发两张不同的图并分别引用提问，再测一轮无引用的「她是谁」→ 检查 `/xh_status` 的图片与图注计数，确认不串图。
7. **联网检索故障演练**：对同一时效问题分别测 AnySearch 正常、超时和 403 → 核对模型是否真的用到来源，且在 403 时老实说明未能核实而不是嘴硬编造。
8. **QQ 同题合答** 打开群聊参与，两人在 3 秒内引用同一条回复追问同一个话题。检查群里只有一轮回答，两条记录在锚定巡查里能互相对照。再换成不同话题，确认各答各的。
9. **QQ 排版** 关闭流式和原生分段，分别试有停顿的长闲聊和含表格的认真回答。核对第二条只发一次，合并转发能打开，文字和表格内容齐全。
10. **星图** 在「试一句话」中查「唐猫三觉怎么点」和「哈基米额度还剩多少」。前一句应找到米雪儿的觉醒，后一句应跳过游戏设定。
