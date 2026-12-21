# 日报与图注接话盲评

[对比工具](../tools/compare_replies.py) 只用 Python 标准库。默认只检查题目、列出调用计划。导入已有答卷可以全程离线完成盲评。两种操作都不会读取密钥或请求模型，也不需要启动 AstrBot。

## 用合成数据跑一次

在仓库外的本机私有目录准备两个 UTF-8 文件。Windows PowerShell 5.1 写入的 UTF-8 BOM 也可以读取。每行一个 JSON 对象，字段值都是字符串，换行写成 `\n`。请勿提交输入、输出或任何真实聊天、账号、图片链接、密钥和配置。

### 冻结题目 `cases.jsonl`

```jsonl
{"id":"晚报题","kind":"daily","variant":"原稿","system":"只输出 JSON，people 数组中每人写 name 和 title。","prompt":"群友甲发了7条消息，给大家讲了三个冷笑话。"}
{"id":"晚报题","kind":"daily","variant":"改稿","system":"只输出 JSON，people 数组中每人写 name 和 title。称号写特点，别带统计数字。","prompt":"群友甲发了7条消息，给大家讲了三个冷笑话。"}
{"id":"屋顶题","kind":"chime","variant":"短答","system":"根据图注接一句短话，话题结束只输出 SKIP。","prompt":"群友乙：[图注：屋顶上晾着一排纸风车]\n群友丙：先收起来吧，快下雨了。\n群友乙：已经收好啦。"}
```

同一个 `id` 表示同一题，`kind` 只能是 `daily` 或 `chime`，同题内保持一致。用 `variant` 区分提示写法，`(id, variant)` 全文件唯一。比较提示时请固定事实、上下文和图注，只改要研究的部分。工具读取一次题目，每个模型都使用每行原样的 `system` 和 `prompt`，不会重新生成图注、下载图片或拼入上一轮答复。`system` 可以为空，`prompt` 需要有正文。

### 已有答卷 `results.jsonl`

```jsonl
{"id":"晚报题","variant":"原稿","model":"模拟松鼠","text":"{\"people\":[{\"name\":\"群友甲\",\"title\":\"冷笑话王（7条）\"}]}"}
{"id":"晚报题","variant":"原稿","model":"模拟海獭","text":"{\"people\":[{\"name\":\"群友甲\",\"title\":\"降温高手\"}]}"}
{"id":"晚报题","variant":"改稿","model":"模拟松鼠","text":"{\"people\":[{\"name\":\"群友甲\",\"title\":\"移动冷气机\"}]}"}
{"id":"晚报题","variant":"改稿","model":"模拟海獭","text":"{\"people\":[{\"name\":\"群友甲\",\"title\":\"笑话收藏家\"}]}"}
{"id":"屋顶题","variant":"短答","model":"模拟海獭","text":"纸风车也赶在雨前回家啦。"}
{"id":"屋顶题","variant":"短答","model":"模拟松鼠","text":"SKIP"}
```

按 `(id, variant)` 关联，行序任意。`text` 保留原答复，即使内容是 JSON 也要作为字符串写入。每个模型对每个组合恰好答一次。重复、缺项、未知组合会使整批导入失败。默认从答卷推断模型集合，指定 `--models` 还能发现整套缺席的模型。离线导入无法核实生成时是否真的使用了这些提示。

### PowerShell 命令

从仓库根目录运行。将 `$work` 指向存放这两个文件的本机目录。`--out` 指向其下尚不存在的目录，工具拒绝覆盖旧结果。

```powershell
$py = '..\AstrBot\.venv\Scripts\python.exe'
$work = Join-Path $HOME '回复盲评'
& $py -B .\tools\compare_replies.py --cases "$work\cases.jsonl" --models 模拟松鼠 模拟海獭
& $py -B .\tools\compare_replies.py --cases "$work\cases.jsonl" --results "$work\results.jsonl" --models 模拟松鼠 模拟海獭 --out "$work\第一轮"
```

第一条等价于加 `--dry-run`，三行题目乘两个模型共计划六次，实际调用零次，也不写文件。第二条只导入，得到两组、六份答卷，其中一份 `SKIP`，一个人物称号含数字。退出码 `0` 表示成功，`2` 表示参数、输入、请求或读写失败。

## 如何评阅和揭晓

同题的所有模型和变体混排，每题独立随机编号，每次运行会重新打乱。题号按 `id` 第一次出现的顺序生成。请保留同一轮的四个文件，用 `(case, label)` 联合关联。`Q001` 的 `R01` 与 `Q002` 的 `R01` 没有固定对应关系。

| 输出文件 | 每份答卷包含的字段 | 给谁看 |
|---|---|---|
| `blind.md` | 按题号、类型和答卷编号分组的正文 | 评阅人 |
| `blind.jsonl` | `case`, `label`, `kind`, `text` | 需要程序读取的评阅人 |
| `key.jsonl` | `case`, `label`, `id`, `variant`, `model` | 组织者单独保管，评完再揭晓 |
| `metrics.jsonl` | `case`, `label` 和下表指标 | 评完后复核 |

盲卷省去原题号、提示、变体与模型字段。正文会遮盖模型名、常见网址和部分密钥格式，无法识别所有自报身份、变体名或个人信息，也可能误遮同名词。分享前请人工检查，只发盲卷。需要判断事实时可按题号另附统一的合成背景。建议先独立记录偏好、是否复述图注、该不该接话和称号贴切度，再用答案表按模型与变体汇总。

指标按遮盖前的回复计算，去掉首尾空白。以下规则只检查形式，语气、事实和接话时机需要人工评阅。

| 指标 | 口径 |
|---|---|
| `chars` | 字符数，包含标点和内部换行 |
| `skip` | 整条严格等于大写 `SKIP` |
| `structured_valid` | 接话为 `SKIP`，或非空单行、至多 85 字且不夹带任意大小写的 `SKIP`。日报支持群日报插件原生的非空称号数组（元素具有 `name`、`user_id`、`title`、`mbti`、`reason` 五个非空字符串），也支持非空 JSON 对象，不接受代码围栏、重复字段、非有限常量。若有下列人物列表，每项须有非空字符串 `title`。这里只做基础结构检查 |
| `person_titles` | 日报顶层 `people`、`persons`、`members`、`awards`、`person_titles`、`titles` 数组中的称号总数。空数组计 0，无对应字段、结构无效或接话时为 `null` |
| `reason_count`、`same_opening_max` | 有理由的条数和理由前两字相同的最大条数。适合找整批「我看」「我把」 |
| `reason_mean_chars`、`decimal_in_reason` | 称号理由的平均长度与含小数的理由数。仍需对照原始统计判断是否夸大 |
| `data_in_titles` | 人物 `title` 中疑似残留数字、百分比、消息数、中文数量词等统计信息的称号数。每项最多计一次，忽略依据和话题标题。与上一项同时为 `null`，带数字的绰号可能误报 |
| `repeat_4gram` | 忽略大小写、标点、下划线和空白后，连续四字符片段中，除首次出现以外的重复片段数除以全部片段数 |
| `prompt_overlap_4gram` | 同样取四字符片段，计算答复中也在 `prompt` 出现的片段比例，便于发现复述图注。两项比例保留四位小数，片段不足或 `SKIP` 时为 0。日报的 JSON 字段本身也会造成重复 |

## 可选的提供商执行模式

> [!WARNING]
> `--execute` 会把完整 `system`、`prompt` 和模型名交给指定提供商。输入、输出和隐藏推理都可能收费，失败或超时也可能计费。`--max-calls` 只限制请求次数，不能限制金额。先按提供商定价核对预算和数据使用条款。离线导入无需此步骤。

仅在决定付费并已配置本机环境时使用。`REPLAY_ENDPOINT` 是完整、可信、以 `/chat/completions` 结尾的 HTTPS 地址，不能带账号、查询参数或片段。`REPLAY_KEY` 保存该服务的密钥，`--key-env` 只传变量名。`REPLAY_MODEL_A`、`REPLAY_MODEL_B` 分别填入要比较的模型标识。没有默认服务、模型、密钥变量或调用额度。地址会作为命令行参数传入，请勿将凭据写进地址。

```powershell
& $py -B .\tools\compare_replies.py --cases "$work\cases.jsonl" --models $env:REPLAY_MODEL_A $env:REPLAY_MODEL_B --endpoint $env:REPLAY_ENDPOINT --key-env REPLAY_KEY --max-calls 6 --out "$work\提供商轮次" --execute
```

只支持返回 `choices[0].message.content` 字符串的兼容接口。每格一次串行 POST，只发 `system`、`user` 两条消息，使用 `max_tokens=2048`、`stream=false`，采样参数由服务商决定。每次连接的套接字超时 45 秒，响应上限 1 MiB。不跟随重定向，不重试。首次失败立即停止，不输出不完整的矩阵，可能留下空目录。再次执行会重新计费。工具不打印服务地址、密钥或服务商返回的错误详情。

每份输入文件上限 16 MiB，最多 128 行题目、12 个不同模型。题号、变体、模型名各限 1–128 个可打印字符，去除首尾空白后再填入。每行 `system` 和 `prompt` 合计最多 65,536 字符，单条答复最多 32,768 字符。执行时需满足题目行数乘模型数 ≤ `--max-calls` ≤ 128，超额会在第一次请求前拒绝。离线可用以下命令验证工具，测试中的网络连接均由模拟对象替代。

```powershell
& $py -B -m unittest discover -s tests -p test_compare_replies.py -v
```
