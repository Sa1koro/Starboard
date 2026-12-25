# 配图素材

[项目首页](../../README.md) · [文档怎么写](../writing.md) · [设计系统](../../design/system/README.md)

README、官网和文档要用的截图、动图、画出来的点缀和标志文件都放在这里，谁写文档谁来取。这一页列出每张图是什么、用在哪，以及界面改了以后怎么重拍、重画。

图里的群、群友和聊天都是编的，页面和后端是真的。

## 重拍

```sh
python tools/panel_shots.py --bridge <AstrBot 目录>/astrbot/dashboard/plugin_page_bridge.js
```

一分钟左右拍完，`panel/` 里的文件全部换新。只重拍一部分，就加 `--only`，后面写 `home`、`patrol`、`chips`、`atlas` 里的一个或几个，用逗号隔开。

- 要装 Chrome 或 Edge。脚本自己开一个无头浏览器，用完就关，不碰你平时用的那个。
- 装了 ffmpeg 才有动图，静态图也会压到 256 色，体积减半，肉眼看不出差别。没装的话动图和从动图里取的那张 `route-replay.png` 跳过，静态图是浏览器给的原样。
- 装了 astrbot 包的环境不用写 `--bridge`。
- 图上有时间，所以每拍一次所有文件都会变。界面没改就不用重拍。
- README 和官网首页照着图写了几个数：听到、想接话、起草、主动开口各几次，还有 `/xh_status` 那张小票。改了 `tools/panel_preview.py` 里的演示数据，重拍以后把这些数一起改掉，没有测试会提醒。
- 页面平时会动：换页时大块依次进来，数字数上去，还在路上的那一环轻轻晃。拍静态图时脚本让页面先别动（在页面的根上写 `data-still`），所以同一个画面每次拍出来都一样；只有「回放」那一段是开着动效拍的。

脚本做的事和人复盘时一样：给九条记录打分，其中六条写了期望回复并批准，然后打开一条记录，点「回放」。所以图上的「已复盘」「已批准」和评分对比里都有数。

## 官网用了哪些

官网首页（源文件是 [`design/site/index.html`](../../design/site/index.html)）直接用这里的图，仓库里不另存一份。发布时 `tools/site_build.py` 只把用到的这几张复制到成品里：

- `panel/` 里的 `home-paper.png`、`home-lobby.png`、`home-tablet.png`、`patrol-record-paper.png`、`chips-members-paper.png`、`atlas-entries-paper.png`、`atlas-probe-paper.png`、`route-replay.gif` 和 `route-replay.png`；
- `brand/` 里的 `icon.svg`、`favicon.png`、`touch-icon.png` 和 `social-preview.png`。

重拍、重画不用管它，文件名不变就行。要改名或者删掉其中一张，先改 `design/site/index.html`，`tests/test_site.py` 会查图在不在、尺寸对不对。首页上带框的图点一下会在页面里放大，放大用的就是这同一个文件，所以这里的图不要另存缩小的版本。

## 面板截图 `panel/`

静态图是 2 倍像素，宽 2400 的图在页面上按 1200 以内的宽度摆。

| 文件 | 拍的是什么 | 打算用在 |
|---|---|---|
| `home-paper.png` | 星庇所（总览）的第一屏，纸片外观 | README「星空板」一节的第一张截图，官网 |
| `home-lobby.png`、`home-tablet.png` | 同一屏，大厅外观和平板外观 | 三套外观并排对比 |
| `looks.gif` | 同一屏在三套外观之间轮流切换，从大厅开始，每套停 1.7 秒 | README 讲外观的地方，官网 |
| `home-dark-paper.png` | 同一屏关了灯，纸片外观 | 导览里讲关灯的地方；不放动图的地方用它代替 `lights.gif` |
| `lights.gif` | 同一屏先亮着（纸片），然后关灯，再在关着灯的纸片、大厅、平板之间轮流切换，每套停 1.7 秒 | README 讲关灯的地方 |
| `home-full-paper.png` | 星庇所从头到尾一整页 | 星空板导览 |
| `home-phone-paper.png` | 星庇所在手机宽度下的样子 | 官网，导览里讲窄屏的地方 |
| `patrol-record-paper.png`、`patrol-record-lobby.png`、`patrol-record-tablet.png` | 锚定巡查：左边是记录列表，右边是一条点名记录的原话、回答、弦能回路和每一环的流水 | README「星空板」一节，导览 |
| `route-replay.gif` | 一条主动开口的记录点了「回放」：回路从「听到」一环一环走到「主动开口」，7 秒 | README「星空板」一节，官网 |
| `route-replay.png` | 上面这段回放的最后一帧，和动图一样大 | 官网：读者的系统设了「减少动态效果」时，用它代替动图 |
| `patrol-review-paper.png` | 一条记录的复盘表单：两项打分、期望回复、备注、批准 | 导览里讲复盘的地方 |
| `patrol-compare-paper.png` | 评分对比：按类型、回复模型、提示词版本分行 | 导览，测评文档 |
| `chips-members-paper.png` | 记忆芯片的引航者一栏：群友名单，和其中一位的印象 | README，导览 |
| `chips-digests-paper.png` | 记忆芯片的意识海一栏：一天里整理出的五段话题摘要 | 导览 |
| `chips-glossary-paper.png` | 记忆芯片的战术短语一栏：群内黑话 | 导览 |
| `atlas-entries-paper.png` | 星图的条目一栏：「星绘」这一条，和它连着的条目 | README，导览 |
| `atlas-aliases-paper.png` | 星图的别名表 | 导览 |
| `atlas-probe-paper.png` | 星图的「试一句话」：这句话里认出了哪些名字，会带给她哪几段 | README，导览，讲设定库怎么查的地方 |

## 画出来的点缀 `art/`

头图、聊天卡片和贴纸不是截图，是在 `design/art/index.html` 这块画板上用设计系统的纸片外观摆出来的，再由脚本一块一块导出：

```sh
python tools/doc_art.py
```

几秒钟画完，不用开预览服务，也不用 ffmpeg。只重画一部分就加 `--only`，例如 `--only banner,sticker-star`。

| 文件 | 画的是什么 | 用在 |
|---|---|---|
| `banner.png` | 页首横幅：星空板铭牌、「小绘精灵」名牌，和一句话走在弦能回路上的样子 | README 页首，按整栏宽度摆 |
| `chat-casual.png` | 闲聊的一段对话，带一次免 @ 续聊 | README「她在群里」，三张并排，每张宽 264 |
| `chat-lore.png` | 卡丘的一段对话：问守护星芒的三个觉醒 | 同上 |
| `chat-assistant.png` | 认真的一段对话：一个技术提问，先给结论 | 同上 |
| `sticker-bubble.png`、`sticker-board.png`、`sticker-chip.png`、`sticker-plane.png`、`sticker-star.png`、`sticker-moon.png` | 六枚章节小贴纸：气泡、星空板、芯片、纸飞机、星星、月亮 | README 的章节标题前面，宽 44 |
| `sticker-first-star.png`、`sticker-scope.png` | 两枚副标志的小贴纸：第一颗星、屋顶的望远镜 | 备用，同样放在章节标题前面，宽 44 |

- 都是 2 倍像素，底是透明的。贴纸外面多描了一圈灰边，放在白底和黑底上都看得清。
- 贴纸图的右边留了一截空白，当作贴纸和标题文字之间的间距，所以写的时候贴纸后面不加空格。
- 要新的一块，就在画板上加一个带 `data-art="名字"` 的块，再往 `tools/doc_art.py` 的清单里添一行。两边对不上，脚本和测试都会报错。
- 卡片里的对话是我们写的示意，不是星绘的原话。卡丘那张的数值取自设定库。

## 标志 `brand/`

标志只有一份画稿，[`design/logo/index.html`](../../design/logo/index.html)，下面的文件都从它导出：

```sh
python tools/logo_export.py
```

几秒钟出完。只要 SVG 和样式表、不开浏览器，就加 `--text`。只重出几张图，就加 `--only`，例如 `--only logo,family`。

脚本还会把贴纸写进纸片外观的样式表。所以改了画稿以后要按顺序跑四步：`tools/logo_export.py`，`design/system/bundle.py`，`tools/doc_art.py`，`tools/panel_shots.py`。

| 文件 | 是什么 | 用在 |
|---|---|---|
| 根目录的 `logo.png` | 插件图标，256 见方：主标志贴在灰蓝的桌面上，底色铺满 | AstrBot 的插件卡片。它只认插件根目录里这个名字，所以不放在 `brand/` 里 |
| `avatar.png` | 头像，512 见方：同一张图，贴纸小一圈，裁成圆的也切不到 | 仓库、群和账号的头像 |
| `social-preview.png` | 分享卡片，1280×640：主标志、铭牌、「小绘精灵」名牌和一句话介绍 | 仓库链接贴到聊天软件里时显示的图，要在 GitHub 的仓库设置里手动上传 |
| `favicon.png`、`touch-icon.png` | 官网图标：32 见方的小图标，和 180 见方的大图标 | 官网的标签页图标，和手机上添加到主屏幕的图标 |
| `family.png` | 标志一家的总览：主标志、小图标、铭牌和两枚副标志 | [命名与设定彩蛋](../brand.md)，宽 840 |
| `icon.svg` | 小图标的矢量文件，和 `views/starboard/icon.svg` 是同一份 | 官网图标。侧栏用的是 `views/` 里那一份，它跟着插件发布 |
| `mark-board.svg`、`mark-first-star.svg`、`mark-scope.svg` | 三枚标志的矢量文件，透明底，带白边：星空板、第一颗星、屋顶的望远镜 | 要别的尺寸时从这里出 |

- `logo.png`、`avatar.png`、`social-preview.png`、`touch-icon.png` 不透明，底色是桌面的灰蓝。`favicon.png` 圆角外面是透明的，`family.png` 切掉的两个角是透明的。
- `family.png` 是 2 倍像素，其余都是成品的实际像素。
- 同一份画稿重出一遍，个别像素会和上一次差一级颜色。眼睛看不出来，但 git 会当成改动。画稿没改就不用重出这几张 PNG。只想知道 SVG 和样式表有没有过期，跑 `python tools/logo_export.py --check`。
- 哪一枚标志用在哪、不能怎么用，见[命名与设定彩蛋](../brand.md)。

## 图里有什么

- 群叫「八十八区开黑群」，八位群友和一晚上的聊天都写在 `tools/panel_preview.py` 里，是编的。
- 模型名和搜索来源是演示用的，不代表推荐配置。
- 时间总是晚上十点多。演示数据是到此刻为止的一晚上，脚本把浏览器的时区调到了此刻正好是晚上十点的那一个。
- 字跟着拍图的机器走，这一批是思源黑体（Noto Sans SC）和 Bahnschrift。换一台机器拍，字可能不一样，所以一批图要在同一台机器上拍完。没有游戏字体，没有官方美术。
- 纸片外观页首铭牌旁边的两枚贴纸是副标志：第一颗星和屋顶的望远镜。
- 星图三张图里的设定文字整理自 BWIKI，沿用 CC BY-NC-SA 4.0，见[许可说明](../../NOTICE.md)。

## 用的时候

- 写替代文字，说图里有什么。上表「拍的是什么」一列可以直接拿来改。
- 动图旁边用一句话把同样的内容说一遍，图没加载出来也看得懂。
- README 里的图都用 `<img>` 写，给宽度，例如 `<img src="docs/assets/panel/route-replay.gif" width="560" alt="…">`。测试会检查每张图在不在、有没有替代文字。
- 头图和贴纸是点缀，替代文字留空（`alt=""`）。章节贴纸直接写在标题文字前面，中间不留空格，例如 `## <img src="docs/assets/art/sticker-star.png" width="44" align="absmiddle" alt="">标题`，这样标题的锚点还是「标题」两个字。
- 不要手工改图。要不一样的画面，改 `tools/panel_shots.py` 里的拍摄清单或者画板，再重拍、重画。

## 还没有的

群里 `/xh_status` 的样子，README 里放的是一段文字样例，由真实的排版函数生成，数字是编的。官网需要图的时候再画。
