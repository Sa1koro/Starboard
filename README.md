<div align="center">

<img src="docs/assets/art/banner.png" width="100%" alt="">

# Starboard · 小绘精灵

**住在《卡拉彼丘》玩家群里的星绘。**<br>
闲聊只说一两句，问到卡丘先翻设定库，正经问题认真答。没人叫她的时候，多半只是听着。

**RP 特别版** · 插件 ID `astrbot_plugin_xiaohui_core` · 当前版本 **v0.6.3** · 支持 AstrBot 4.29.4 和 4.30.x · [AGPL-3.0-or-later](LICENSE)

[官网](https://sa1koro.github.io/Starboard/) · [朝露公馆说明书](docs/tavern.md) · [装进你的群](#装进你的群) · [安装与使用](docs/usage.md) · [术语表](docs/glossary.md) · [路线图](docs/roadmap.md) · [更新日志](CHANGELOG.md) · [全部文档](#文档)

</div>

> “那您知道吗，星庇所的屋顶，可是本地区第二好的观星场地。虽然是我自己自封的啦。”
>
> —— 星绘，[卡丘通讯 · 好感度 8](wiki/readable/角色/星绘_档案馆.md)

你找到的是 `rp` 分支。比起[正式版](https://github.com/Sa1koro/Starboard)，这里多一间**朝露公馆**（角色扮演玩法）：星绘家的老宅，群友可以在这里和她轮流写一场戏，一个人来也行。它不发 Release，要[自己打包](#装进你的群)。

Starboard（星空板）是一个 [AstrBot](https://github.com/AstrBotDevs/AstrBot) 插件，给《卡拉彼丘》玩家的 QQ 群接上一位「星绘」。星绘是游戏里的角色，群里叫她小绘。她用的模型由你来选，这个插件管的是另外几件事：什么时候开口，用哪种口气，记得谁，设定从哪查。这是玩家自己做的项目，和游戏官方没有关系。

## <img src="docs/assets/art/sticker-bubble.png" width="44" align="absmiddle" alt="">她在群里

每句话进来，小绘先分清这是哪一种，再决定怎么答。这叫**三态路由**，不用谁来切换。

<p align="center">
<img src="docs/assets/art/chat-casual.png" width="264" alt="闲聊模式的一段对话。阿橘 @小绘：上号！小绘：这就来，前辈先开房间吧。26 秒后阿橘没有 @，接着说：你好话唠。小绘：才说了两句就被嫌弃了呀……好嘛，那我专心给你加护甲。">
<img src="docs/assets/art/chat-lore.png" width="264" alt="卡丘模式的一段对话。咸鱼翻身：守护星芒三个觉醒都是什么效果？小绘：一觉是 5 秒的持续回甲，一共 20 点，打不断。二觉是破甲时头顶飞出一颗闪光，2 秒后致盲敌人。三觉最直接，再补 35 点护甲。">
<img src="docs/assets/art/chat-assistant.png" width="264" alt="认真模式的一段对话。不吃香菜：认真问一下，Docker 和 Podman 自建服务差在哪？小绘：先说结论：差在有没有常驻的后台进程。Docker 靠 dockerd，默认要 root；Podman 没有守护进程，默认不用 root。已经在用 compose 就不用换。">
</p>

<p align="center"><sub>三张卡片是示意，群友是编的，实际措辞取决于你选的模型。</sub></p>

| 模式 | 什么时候 | 她怎么答 |
|---|---|---|
| **闲聊** `casual` | 搭话、约上号、吐槽、玩笑 | 一两句短话。不带括号里的动作旁白，不每句都往游戏上扯 |
| **卡丘** `lore` | 提到卡拉彼丘的角色、技能、世界观 | 先翻随包的设定库。接梗点到为止，问技能和数值就把条件讲全 |
| **认真** `assistant` | 技术、对比、排障这类正经提问 | 先给结论，再讲依据和适用条件。缺关键信息就追问一句，查不到就直说 |

比怎么答更难的是**什么时候开口**。打开察言观色（没被点名时，也判断要不要接话）以后：

- 有人发截图、发新闻，或者问了个没带问号的问题，她先等一等，给别人留时间。
- 她发出回复后，默认 90 秒内可以免 @ 接着聊两轮。几个话题穿插着聊也能回到原话。开启模型判断后，其他群友也能自然加入。
- 有人引用那句话先答了，或者问的人自己说「算了」，她原本想说的那句就撤掉。中间插进别的话题不要紧，她会引用原话再接。
- 群里只剩贴纸、笑声和空转发，她不凑热闹。有人叫她安静，她就真的安静一阵。

## <img src="docs/assets/art/sticker-board.png" width="44" align="absmiddle" alt="">星空板

在设定里，星空板是星绘记病例用的那块旧平板，左边的屏幕已经坏了。在这里它是小绘的运行面板，从 AstrBot 后台的「扩展功能 → 星空板」打开。

<img src="docs/assets/panel/home-paper.png" width="100%" alt="星空板的首页「星庇所」。一个群这次听到 195 句、想接话 11 次、起草 7 次、主动开口 3 次。下面是一句话正走到哪一环、她现在的各项设置，和这一天每小时的消息量。">

**小绘又没接话？** 翻回那句话看一眼。开了[群聊审阅](docs/usage.md#群聊审阅)的群，她听到的每一句都留着一条「弦能回路」，也就是这句话的去向：想没想接，判断怎么说，起草了没有，最后发没发出去，每一环用了多久、花了多少 Token。

<p align="center">
<img src="docs/assets/panel/route-replay.gif" width="560" alt="一条主动开口的记录正在回放。回路从「听到」依次走过「想接话」「判断」「起草」，最后到「主动开口」，下面的流水同步亮起。">
</p>

面板一共四页，首页之外还有三页：

<table>
<tr>
<td width="50%"><img src="docs/assets/panel/patrol-record-paper.png" width="100%" alt="锚定巡查：左边是记录列表，右边是一条点名记录的原话、回答、弦能回路和每一环的流水。"></td>
<td width="50%"><img src="docs/assets/panel/atlas-entries-paper.png" width="100%" alt="星图：左边是设定库的条目列表，右边是「星绘」这一条，和用星星连线画出来的相关条目。"></td>
</tr>
<tr>
<td valign="top"><b>锚定巡查</b> · 逐条记录与复盘<br>她听到的每一句走到了哪一环。可以分开给「该不该开口」和「说得怎么样」打分，写下更想要的回答。</td>
<td valign="top"><b>星图</b> · 卡丘设定库<br>随插件带的设定库。翻条目，查别名，看哪些条目连在一起。</td>
</tr>
<tr>
<td><img src="docs/assets/panel/chips-members-paper.png" width="100%" alt="记忆芯片：左边是群友名单，右边是其中一位的卡片，写着观测记录、个性语录、生活和综合档案。"></td>
<td><img src="docs/assets/panel/atlas-probe-paper.png" width="100%" alt="星图的「试一句话」：输入「小绘，守护星芒冷却要多久」，下面列出认出的名字「守护星芒」，和会带给她的四段设定。"></td>
</tr>
<tr>
<td valign="top"><b>记忆芯片</b> · 群友印象<br>她对每位群友的印象，一个人一枚。旁边两栏是意识海（话题摘要）和战术短语（群内黑话）。记错了可以让她单条忘掉。</td>
<td valign="top"><b>试一句话</b> · 星图里的一栏<br>写一句群里的话，看设定库认出了哪些名字、会把哪几段带给她。只查库，不调模型。</td>
</tr>
</table>

**还没装，想先翻翻？** [官网](https://sa1koro.github.io/Starboard/)上有一页[星图试用](https://sa1koro.github.io/Starboard/atlas.html)，打开就是这块面板。星图读的是真的设定库，翻条目、查别名、[试一句话](https://sa1koro.github.io/Starboard/atlas.html?tab=probe)都能用，查询就在你的浏览器里做。另外三页放的是编的示例，群和群友都不存在。

审阅默认是关的，要一个群一个群地开。没开的群，面板上只有次数，没有原话。开之前先跟群友说清楚存什么、谁能看、存多久。

看久了可以换一套房间外观（界面主题）：纸片、大厅、平板。手机上也能用。

<p align="center">
<img src="docs/assets/panel/looks.gif" width="720" alt="同一页在大厅、平板、纸片三套外观之间轮流切换。">
</p>

晚上看得刺眼就关灯，三套外观各有一份暗色。没特意选的时候，它跟着 AstrBot 面板的深浅色走。

<p align="center">
<img src="docs/assets/panel/lights.gif" width="720" alt="同一页先亮着，然后关灯：纸片、大厅、平板三套外观依次换成暗色的样子。">
</p>

不想开后台，在群里发 `/xh_status`（或者 `/星空板`）也行。回的是一份纯文本读数，叫「星绘弦序列」，手机上一屏看完：

```text
✦ 星绘弦序列 · v0.6.3
弦序列稳定，运行 13 小时 0 分

【本次观测】
听到 195 条，想接话 11 次
点名 8 次，续聊 5 次
主动开口 3 次

【模式】自动
闲聊 11 / 卡丘 1 / 认真 1

【记忆】
卡丘设定 2,307 条
群友 5 人，黑话 3 条
摘要 5 段

详细读数：/xh_status 详细
```

## <img src="docs/assets/art/sticker-chip.png" width="44" align="absmiddle" alt="">她靠什么

- **三态路由**：每句话先在本地分成闲聊、卡丘、认真三种，不额外调用模型。管理员可以用 `/xh_mode` 临时锁定一种。
- **察言观色**：没被点名时，判断是听着还是开口。默认由本地规则判断，也可以交给一个单独配置的轻量模型（[Planner](xiaohui/planner.py)）。它只选动作，怎么说仍由回复模型决定。[配置举例](docs/usage.md#群聊参与设置) · [回放用例](docs/evaluation.md#v05-群聊回放)
- **星图**（卡丘设定库）：随插件带一份离线 SQLite 库，2,307 段，其中 31 条是星绘第一人称的笔记。查询在本地完成，不花嵌入费用。「信」「明」「令」这种单字角色名，要有语境才算数。
- **群记忆**：最近 25 条原话留在手边，每攒够 40 条在后台整理一次。整理出三样：记忆芯片（群友印象）、意识海（话题摘要）、战术短语（群内黑话）。
- **显影**（图片理解，可选）：可以让一个便宜的识图模型先把群里的图写成一两句图注，聊天模型只读图注（`caption_only`）。她按引用和发言人把图和话对上，少认错图。
- **天文望远镜**（联网预查，可选）：问到模型发布、价格、新闻这类会过期的事，先查公开资料再答。内置搜索、必应和 AnySearch 按顺序试，一家没额度就换下一家，都查不到就告诉她别凭印象编。

每样东西的叫法和对应的配置项，见[术语表](docs/glossary.md)和[安装与使用](docs/usage.md#插件配置参考)。

## <img src="docs/assets/art/sticker-plane.png" width="44" align="absmiddle" alt="">装进你的群

需要 AstrBot 4.29.4 或更高版本、一个接好的消息平台，和你自己的聊天模型。建议先在人少的测试群里跑通。

1. **打包。** RP 版不发 Release，[那里](https://github.com/Sa1koro/Starboard/releases/latest)只有正式版。把 `rp` 分支拉下来，在仓库根目录运行打包工具，生成 `dist/astrbot_plugin_xiaohui_core-v0.6.3-rp.zip`。只用 Python 标准库，设定库已经在包里。

   ```sh
   git clone -b rp https://github.com/Sa1koro/Starboard.git
   cd Starboard
   python tools/package_plugin.py
   ```

2. **安装。** 在 AstrBot 的插件管理里选「从文件安装」，上传这个 ZIP。从旧版本升级、从正式版换过来也是这一步，插件 ID 不变，动手前先备份运行数据目录和配置。装好以后别点插件卡片上的「更新」，那会换回正式版，原因见[以后升级](docs/usage.md#以后升级)。
3. **导入人格。** 打开 [persona.json](persona.json)，在 AstrBot 人格管理里新建或更新星绘人格，`begin_dialogs` 保持为空，再给目标群选好人格和聊天模型。
4. **验收。** 在群里发 `/xh_status`，确认「卡丘设定」一行是 `2,307 条`。再各试一句闲聊、一句卡丘技能问题和一句技术提问，然后再发一次 `/xh_status`，看「模式」一栏三个计数的变化。

刚装好时，她只在被 @ 的时候回话。想要免 @ 续聊和主动搭话，按[群聊参与设置](docs/usage.md#群聊参与设置)打开察言观色并填好白名单。后台提供十组通用设置和一组[朝露公馆与禁书库设置](docs/usage.md#朝露公馆和魔法禁书目录)，详见[插件配置参考](docs/usage.md#插件配置参考)。只有主动起草需要另外指定 `chime_provider_id`。

**数据与费用提醒：** 群聊记忆（`enable_group_memory`）默认开启，会在插件运行数据目录里记下群消息、图注和群友印象，并按阈值调用摘要模型。打开框架的被动识图也会产生模型调用。部署到群里之前，请确认群成员知情，并按预算选好主模型、摘要模型和识图模型。见[数据、费用与清理](docs/usage.md#数据费用与清理)和[后台配置核查清单](docs/token-budget.md#后台配置核查清单)。

| 命令 | 做什么 |
|---|---|
| `/xh_status`、`/星空板` | 看本群的星绘弦序列。后面加「详细」看完整读数 |
| `/xh_mode 闲聊`、`卡丘`、`认真`、`自动` | 管理员临时锁定一种模式，或者恢复自动 |
| `/xh_digest` | 看本群最近的话题摘要和群友印象 |
| `/朝露公馆`、`/公馆`、`/rp` | `/公馆 共演 场景` 邀请群友一起接戏，`/公馆 开始 场景` 单人开场，玩法见[朝露公馆说明书](docs/tavern.md)。可接入[本地同人小说库](docs/usage.md#朝露公馆和魔法禁书目录) |

其余的配置、升级和排错都在[安装与使用](docs/usage.md)里。想挂源码目录或者从链接装，先看[别的装法](docs/usage.md#别的装法)。

## <img src="docs/assets/art/sticker-star.png" width="44" align="absmiddle" alt="">为什么做这个

我们群里的主力都是《卡拉彼丘》重度玩家，最初只想要一个星绘口吻的机器人陪大家聊天。从 2026 年 3 月改到现在，群聊 AI 常见的坑差不多踩了一遍：

1. **游戏太小众，模型不认识。** 聊着聊着就编技能数值和剧情，或者串到别家游戏的设定上。早先把整站 BWIKI 塞进向量知识库，召回不稳，语气也死板，最后还是得把设定硬塞进人格提示词里托底。
2. **平时水群太话痨。** 设定塞多了，她动不动就是一大段长文加一串括号里的动作，手机一屏全是她。往「像真人」上调，又容易跑偏成油腻网友或者卑微客服。别人聊得正欢，她乱插话也很扫兴。
3. **正经问题两头不讨好。** 写死短答，专业问题就没信息量。不限制，她什么话题都往弦序列和星芒咖啡上类比，玩一两次有意思，每条都这样就像复读机。

三件事互相打架，一段提示词管不过来。所以现在的做法是拆开：先分模式，再把设定库、发言时机和群记忆各自单独迭代。

每一轮怎么测的、测出了什么，都留在[测评档案](docs/evaluations/README.md)里。比如同一句「借我两张表情包好不好」，单看很可爱，十条连读却让人想歇会儿，这轮的实测和读后感在[五模型群日报与第二期试评](docs/evaluations/04-daily-models.md)。

## <img src="docs/assets/art/sticker-moon.png" width="44" align="absmiddle" alt="">名字和接下来

仓库原来叫 `Strinova_wiki`，只用来抓 BWIKI。小绘成了主体以后改名 **Starboard**：既是星绘那块旧平板「星空板」，也是英语里船的右舷，这个词原本的意思是「掌舵的那一侧」。游戏里玩家的身份正好叫「引航者」。完整的考据和落选的名字在[命名与设定彩蛋](docs/brand.md)。

星空板上还空着四格：**生涯**（战绩）、**沙盘推演**（战术板）、**联邦快报**（视频省流）、**屋顶**（评论区冲浪）。在那之前，先把官网和文档收拾好，再教她认人：群友发来卡丘角色的图，她得说得出是谁。先后顺序和每一项的前提见[路线图](docs/roadmap.md)。

## 文档

| 你是 | 先看 |
|---|---|
| 路过，想知道这是什么 | 这一页 · [官网](https://sa1koro.github.io/Starboard/) · [命名与设定彩蛋](docs/brand.md) · [路线图](docs/roadmap.md) · [更新日志](CHANGELOG.md) |
| 要把小绘装进自己的群 | [朝露公馆说明书](docs/tavern.md) · [安装与使用](docs/usage.md) · [省 token 与后台核查](docs/token-budget.md) · [术语表](docs/glossary.md) |
| 要改代码或者改文档 | [参与开发](CONTRIBUTING.md) · [架构设计](docs/architecture.md) · [设计系统](design/system/README.md) · [文档怎么写](docs/writing.md) · [Wiki 维护](wiki/README.md) |
| 要做测评、选模型 | [测评档案](docs/evaluations/README.md) · [测评方法与回归验收](docs/evaluation.md) · [同题盲评](docs/compare-replies.md) · [群日报设置](docs/evaluations/daily-settings.md) · [长期角色扮演实践](docs/roleplay-research.md) |

## 仓库结构

```text
main.py               AstrBot 插件入口、钩子、工具与命令
metadata.yaml         插件 ID 与版本信息
logo.png              插件图标，由 design/logo/ 导出
_conf_schema.json     后台配置与默认值
persona.json          星绘人格模板
caption_prompt.txt    可选的群聊识图提示词
xiaohui/              三态路由、设定检索、发言时机、续聊、群记忆、图片关联
extensions/library/   RP 特别版的朝露公馆和禁书库
views/starboard/      星空板面板，由 design/ 生成
views/observatory/    星空板（旧版）
data/                 随包发布的离线设定库 strinova_lore.sqlite3
wiki/                 BWIKI 快照、设定库可读版、31 条星绘笔记、抓取与重建脚本
design/               面板的设计系统、页面源文件、官网的源文件、标志和文档配图的画板
docs/                 使用指南、术语表、架构、测评、路线图，配图在 docs/assets/
tools/                打包、测评汇总、token 审计、面板预览、拍配图、导出标志、生成官网
tests/                离线回归测试
.github/workflows/    检查、生成并发布官网。RP 版的说明书改了，官网也跟着重新发布一次
LICENSE、NOTICE.md    代码许可全文；设定资料的许可与署名
```

`design/`、`docs/`、`tools/`、`tests/` 和 `wiki/` 不进插件包，包里有什么由 `tools/package_plugin.py` 的清单决定。

想知道小绘的设定库里到底有什么，打开[设定库总览](wiki/readable/总览.md)，里面的文字直接从 SQLite 导出。

仓库由原先的 `Strinova_wiki` 更名为 `Starboard`，完整保留了提交历史。原先的 BWIKI 抓取脚本和页面快照集中在 [wiki/](wiki/README.md)。

## 数据来源与许可

游戏设定资料整理自[卡拉彼丘 BWIKI](https://wiki.biligame.com/klbq/)与项目维护的[星绘笔记](wiki/notes.json)（后者采用第一人称口吻，含适度创作表达）。游戏数值随赛季变动时，以对应版本的官方公告为准。本项目为非官方玩家社区项目，游戏角色、设定与 Wiki 内容的权利归各自权利人所有。仓库和发布包都不含官方美术素材，这一页的图全部是自己画的，或者是从本地预览里拍的，图里的群和群友是编的。

代码以 [AGPL-3.0-or-later](LICENSE) 发布。修改后通过网络向他人提供服务时，也要向这些用户提供源码。

`wiki/` 下的 BWIKI 快照、可读版、星绘笔记，以及随包发布的设定库，改编自卡拉彼丘 WIKI，沿用原站的 [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)，不得用于商业用途。署名和改动说明见 [NOTICE.md](NOTICE.md)。这一页里星图的两张截图带着设定库的文字，同样适用。
