# 朝露公馆的实现

[朝露公馆](README.md) · [说明书](manual.md) · [架构设计](../../docs/architecture.md) · [参与开发](../../CONTRIBUTING.md)

写给改代码的人：公馆怎么接进小绘，每一部分怎么工作，改了一处还要改哪里。

朝露公馆和禁书库是同一个[随包扩展](../../docs/architecture.md#随包扩展)，ID 是 `library`。代码、配置键和文件名里，公馆都叫 `tavern`。扩展的加载、打包和面板接口按公共版的约定，这一页只写公馆自己的部分。

## 和正式版差在哪

公馆的东西都放在这个文件夹里。放不进来的只有下面几处，改动很小，从 `main` 合过来时留意它们就够了：

| 共用的文件 | 多出来的 | 为什么放不进来 |
|---|---|---|
| `main.py` | `cmd_tavern` 命令、`MANOR_ACTIONS`、`self.tavern` | AstrBot 只给插件主模块里登记的命令接上插件实例。命令在这里分清是接戏还是问设定，然后转给 `Tavern.command` |
| `xiaohui/settings.py` | 设置组名 `tavern` | 设置分组和旧键的迁移都在这里做 |
| `tools/package_plugin.py` | 包名末尾的 `-rp`，和 `manifest.json` 写了 `"guide": true` 时多带的 `guide.html` | 打包工具是共用的 |
| `design/system/bundle.py` | 说明书从哪合、合到哪 | 说明书的样式来自设计系统 |
| `tools/audit_token_budget.py`、`tests/test_plugin_replay.py`、`tests/test_release.py` | 替身和夹具里的几行 | RP 版的包里带着扩展，每条消息都先问公馆，私聊也算 |
| `README.md` | 开头的一段提示 | 说明这是哪条分支，下面的安装步骤装的是哪一版 |

另有三个文件只有这条分支有，位置由工具决定：[manual.yml](../../.github/workflows/manual.yml) 要在 `.github/workflows/`，[test_tavern.py](../../tests/test_tavern.py) 和 [test_novels.py](../../tests/test_novels.py) 要在 `tests/`，测试命令才找得到。

其余文件和 `main` 一字不差，包括 `docs/`、`CONTRIBUTING.md`、`design/system/README.md` 和根目录的 `CHANGELOG.md`。公馆的事不写进去，`test_tavern.py` 会查。正式版的改动先进 `main`，再合进 `rp`，反方向不合。

## 接戏

[tavern.py](tavern.py) 按会话和发言人保存单人剧情。群内共演按平台实例、机器人和群号共享剧情，即使框架把群会话按人拆分，也能接续。玩家以本场编号和角色名标记，生成和发送按场次排队。重开后重新分配场次号，过期引用和排队中的旧台词会被丢弃。

命令和接戏入口都先于 AstrBot 的群消息持久化与上下文感知。命中后拦住默认模型请求，使用 `context.llm_generate` 直接生成，`event.send` 送出带「【朝露公馆】」标记的文本，再结束事件。改名以前的「【酒馆】」同样认得。没打斜杠的「@小绘 朝露公馆」多半是在问设定，后面不是开场、加入这类动作时按普通消息放行。引用标记、引用命令和近期玩家消息 ID 用于拦截带旧台词的引用。普通消息继续进入群聊流程。

每场保留开场和最近的完整轮次，发送成功后才加入剧情。重开或退出会取消生成，发出前再核对本场是否仍有效。小说库和场景记录仅驻留内存，普通群聊记忆库和「星图」都独立于朝露公馆。

## 禁书库

[novels.py](novels.py) 在首次使用时从本机 TXT 建索引。按段落和分隔线切块，去重，按规则跳过部分作者说明和考据。各类正文及相邻段落使用相同的切分和检索规则。中文二元、三元词组按逆文档频率加权。

开场优先匹配带星绘对白的文风样本，本轮动作再找一段相关情境。每轮最多给两段，每段最多 520 字，参考文本只放进当轮请求。模型通过提示中的示例模仿文风，模型权重由提供商管理。

[module.py](module.py) 让面板上的「禁书库」和公馆读同一份索引，[page.js](page.js) 画那一页。查看权限按 `tavern_readers` 里的后台登录名核对，每次请求都查。

## 说明书

网页版只有一份，面板、离线分享和官网藏着的那一页用的都是它。源文件在 [guide/](guide/index.html)：

| 文件 | 管什么 |
|---|---|
| `index.html` | 正文：发起共演、加入共演、单人剧情三段，和下面的「随手查」 |
| `guide.css` | 只有说明书才用的排版，其余样式来自[设计系统](../../design/system/README.md) |
| `guide.js` | 三段之间的切换，和命令旁边的复制按钮 |

`python design/system/bundle.py` 把它们合成 [guide.html](guide.html)，`tests/test_panel.py` 会检查它是不是最新的。

- **面板**：禁书库页面发来 `{"guide": true}` 时，`Extension.panel` 核对权限后整页返回，显示在沙盒 iframe 里。下载的离线版是同一份。
- **官网**：`guide.html` 有改动推到 `rp` 分支，[manual.yml](../../.github/workflows/manual.yml) 就让官网重新发布一次。官网那边怎么取，见[设计系统说明](../../design/system/README.md#官网)。

## 改了这里，还要改哪里

| 改了什么 | 跟着改什么 |
|---|---|
| 玩法、命令 | [文字版说明书](manual.md)和网页版 `guide/index.html`，两份都要改，再跑一次 `python design/system/bundle.py` |
| `config.json` | [公馆首页的设置表](README.md#设置)。标题和说明要一字不差，`test_tavern.py` 会查 |
| 新增 Python 文件 | `manifest.json` 的 `python`，不写进去就不会打包 |
| 版本号 | 从 `main` 合过来以后，[公馆首页](README.md#装进你的群)里安装包的名字 |
| 任何看得见的变化 | [公馆的更新日志](CHANGELOG.md) |

改完以后，`python -m unittest discover -s tests` 全部跑一遍，再打包，解压到空目录里加载一次。

## 叫法

用词以[术语表](../../docs/glossary.md)为准，这里只列公馆自己的。

| 叫法 | 意思 | 不再用 |
|---|---|---|
| **朝露公馆** | 和星绘轮流写一场戏的玩法，也就是 RP。名字是星绘家在艾顿城的老宅。命令是 `/朝露公馆`，简写 `/公馆`、`/rp`；旧的 `/酒馆` 留着。代码和配置键里叫 `tavern` | 酒馆 |
| **单人剧情** | 一个人和星绘演。在群里别人看得见，只有本人能往下接 | |
| **共演** | 几个群友和星绘演同一场戏。每群同时最多一场 | |
| **场次** | 一场共演的编号，写在回复开头，像 `#A1B2C3`。重开以后换新编号，引用旧场次接不上 | |
| **主持** | 开场的人，可以重开或结束这一场。主持离场后由下一位玩家接手 | |
| **接戏** | 写自己的下一句台词或动作：发 `/rp` 加台词，或者引用本场的回复 | |
| **禁书库** | 「茵蒂克丝 · 魔法禁书目录」。本机小说 TXT 建的索引，也是星空板上试读它的那一页。和星图是两个库 | |
