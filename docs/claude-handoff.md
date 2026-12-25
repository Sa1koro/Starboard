# 星空板前端交接 · v0.6.0

> 2026-12-25 更新：下面四件前端工作都做完了，改了什么见 [v0.6.3 的更新日志](../CHANGELOG.md)。请求参数和扩展约定已经写进[设计系统](../design/system/README.md#四个页面)和[架构设计](architecture.md#随包扩展)，以后以那两页为准。这一页留作交接记录，不再更新。

从 `feat/conversation-threads` 的 v0.6.0 开始。公共页面、回复模型与口吻筛选、页码输入、每页条数、多人续聊和复核回路已经接通。重点打磨实际查一条漏接、对比不同模型以及连续审阅几十条时的操作体验。

## Claude 接手的前端工作

1. **长模型名与窄屏**　用带多层提供商前缀的长 ID 检查三套外观及深浅色。让用户能看清模型名的末尾，完整 ID 可通过键盘或触屏查看。宽度 390、800、1450 像素各看一次。留意五个导航项时的换行。
2. **巡查效率**　连续看 100 条，检查列表回到顶部、选中行定位、页码焦点和详情滚动。自动刷新或切换筛选时保护正在填写的评分和示范。注意区分全群计数与筛选命中数。
3. **回路解释**　让人一眼看出「谁在接哪一段」「为什么这条草稿没发」「记录的是供应商返回还是配置模型」。用同一条短句回放多轮续聊、复核跳过、复核不可用、只有部分正文和旧记录缺字段的情况。
4. **设置说明**　插件配置页由 AstrBot 原生渲染，十组标题、折叠状态、字段说明在 [配置定义](../_conf_schema.json)。若写文案，同步 [按用途调设置](usage.md#按用途调设置) 和 [配置参考](usage.md#插件配置参考)。旧版隐藏字段用于自动迁移，键名、默认值和读写逻辑由后端维护。

## 代码位置

- 页面源文件在 [结构](../design/pages/index.html)、[逻辑](../design/pages/pages.js)、[样式](../design/pages/pages.css) 和 [演示数据](../design/pages/demo-data.js)。组件和主题在 `design/system`。两份单文件 HTML 由构建脚本生成。
- 联调入口是 `API.post(name, body)`。`queryRecords` 同时供手动读取和定时刷新调用。请求返回的 `total` 是完整匹配数，`items` 是本页结果。先筛选再分页由 [review.py](../xiaohui/review.py) 处理。[panel.py](../xiaohui/panel.py) 检查用户和群权限。

| 请求 | 用途 |
|---|---|
| `panel` 的 `boot` | 当前群和按账号授权的 `pages[]`，元素包括 `id`、`title`、`subtitle` |
| `panel` 的 `counts` | 当前群的状态计数和去重后的 `models[]`。选项来自该群已有记录 |
| `review` 的 `list` | `kind` 取 `all / direct / followup / chime / silent` |
| `panel` 的 `records` | `kind` 取 `near / idle`，分别是想接没接、旁听 |
| `review` 的 `detail` | 按 `group` 和 `id` 读取详情。`decision` 有接话关系、间隔消息、续聊依据、配置模型、模型依据、回复方式和起草状态。`trace.recheck` 提供复核结果和用量。字段均可能缺失 |

两个列表接口均接受 `group`、`status`、`kind`、`q`、`model`、`mode`、`page` 和 `size`。模型与口吻按完整值精确匹配，省略表示不限，空串表示未记录。口吻取 `casual / lore / assistant`。界面中的 `__none` 在提交前转为空串。页码从 1 起算，接口每页 1 到 100 条。页面默认 30 条，可选 15、30、50、100。改变筛选回到第一页，改变条数时保留原页第一条所在页。清空筛选保留每页条数。

回复模型优先展示供应商返回的模型名，取不到时用会话配置或主动起草配置。不同前缀可能指向同一模型，单靠字符串差异无法判断是否发生回退。判断、显影属于独立调用。历史的空值按原样展示。

## 独立扩展约定

公共分支提供加载接口。专属功能在独立分支的 `extensions/<id>/` 下维护，按公共分支到专属分支的方向同步。普通安装包带空注册表。用 [打包工具](../tools/package_plugin.py) 生成定制安装包后再安装或解压挂载。

| 文件 | 内容 |
|---|---|
| `manifest.json` | `title`、`subtitle`，可选 `python` 数组列出同目录的额外 Python 文件。目录名即页面 ID |
| `config.json` | 合入 AstrBot 配置的字段或对象组。扩展组按自己的键读取 |
| `module.py` | `Extension(plugin)` 实现异步 `intercept(event, quote, reply_id)`、`panel(username, body)`、`close()` 和同步 `permitted(username)`。拦截返回真时结束普通消息处理。导航和每次请求都校验权限 |
| `page.js` | 注册 `window.StarboardPages[id]`，接收 `{root, el, fill, request}`。`request(body)` 自动设置 `action=extension` 和 `page=id`。数据由鉴权后的请求读取 |

## 提交前验收

- 先运行 `python design/system/bundle.py`，再运行 `python design/system/bundle.py --check`、`python -m unittest discover -s tests -q` 和 `python tools/package_plugin.py`。
- 用 `design/starboard-pages.html#patrol` 试筛选、输入页码回车、越界、Esc、跳转、切换条数和清空。用真实安装包在有权限的测试群再核对跨页、换群、定时刷新、撤回权限和草稿恢复。
- 两位群友分别聊推理和晚饭，第一位追问「你怎么知道我做的梦」，再请第三位接「那我呢」。确认回路能够区分原话题成员与新成员。
- 在起草期间穿插无关发言，查看引用原消息的结果。再试有人已经给出相同答案，确认完整草稿、未发原因和复核用量都能读到。旧记录缺少字段时直接省略对应行。
