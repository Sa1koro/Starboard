# 卡拉彼丘 Wiki 维护指南

[返回小绘精灵](../README.md) · [历史数据变更](CHANGELOG.md) · [页面索引](klbq/index.json) · [星绘笔记](notes.json)

这里集中保存小绘设定库的原始物料和更新工具，和插件本身放在同一个仓库里维护。平时只安装或使用小绘精灵不需要动这里的脚本，随包已经带好了构建好的 SQLite 设定库；只有要同步《卡拉彼丘》新版本、补角色剧情、修旧数值或调整别名规则时，才需要用到这里。

下文的命令都从**仓库根目录**运行。推荐 Python 3.11 或 3.12，并确保 `sqlite3` 支持 FTS5。用 `python -c "import sqlite3; print(sqlite3.sqlite_version)"` 可以查看 SQLite 版本。

## 看懂三类数据

| 路径 | 用途 | 更新方式 |
|---|---|---|
| [klbq/](klbq/) | 2026-11-09 的 BWIKI 页面快照，共 902 页 | 抓取后核对索引和链接 |
| [notes.json](notes.json) | 从旧版星绘人格整理的 31 条第一人称笔记 | 手工校订，使用 `title`、`body` 两个非空字符串 |
| `clean_kb/` | 五份分组 Markdown 预览和候选 SQLite 库 | 本地构建，Git 忽略 |
| [knowledgebase/](knowledgebase/) 和 [Knowledgebase_offline/](Knowledgebase_offline/) | 兼容旧导入流程的七卷合并版及去链接版 | 按需重建，插件不读取它们 |
| `../data/strinova_lore.sqlite3` | 小绘实际读取的随包数据库 | 验证后显式执行 `--install` |

## 最常用的操作：离线重建

只用 Python 标准库，无需密钥、联网或安装抓取依赖。

```sh
python wiki/scripts/build_clean_kb.py
```

默认读取 `wiki/klbq/index.json`、索引指向的页面和 `wiki/notes.json`。脚本会检查页面数量和路径，构建临时库，通过 SQLite 与 FTS5 完整性检查后再替换候选库。可以用 `--source`、`--notes` 和 `--output` 指定其他输入与预览目录。显式传入的相对路径按当前工作目录解析。

当前快照的基准为 306 页保留、596 页跳过、2,307 个片段（含 31 条主观笔记）、106 条别名映射。更新之后数量可能变化。应当审查变化的原因，尤其是大批量消失的页面。

1. 先在预览里搜索具体句子，例如「觉醒三生效后」。检查数值、前后文和是否混入旧改动历史。
2. 核对 [星绘原页](klbq/pages/星绘.md) 或相应的原文。每页的 frontmatter 含 `source`、`pageid`、分类和标题。
3. 确认后再运行下面的命令，将完整库同步到当前工作副本，运行测试并重新打包。

```sh
python wiki/scripts/build_clean_kb.py --install
python -m unittest discover -s tests -v
python tools/package_plugin.py
```

`--install` 只更新本地仓库的随包数据库。已经安装的机器人需要使用新包更新。测试抓到的几页只用于预览，别把它们当全库安装。

## 如何补资料

- **角色语气和主观回忆**。编辑 [notes.json](notes.json)。这部分检索优先级高，避免把一种合理猜测写成官方事实。比如可以让星绘邀请前辈试喝新品，不能仅凭版本号就认定配方是开服纪念。
- **缺失页面或新版本**。优先从来源重新导出完整快照。只修改旧导出或预览，下一次生成会覆盖改动。
- **别名和清洗规则**。编辑 [build_clean_kb.py](scripts/build_clean_kb.py) 中的 `STRONG_ENTITY_ALIASES`、`CONTEXTUAL_ENTITY_ALIASES` 和过滤条件。像「信」「明」这样的单字需要上下文，增加别名时也要测普通中文的误命中。

构建时排除公告、声优履历、画廊等分类和大部分投稿，保留白名单中的社区世界观整理。进入 SQLite 的正文按下面的规则整理，目的是让模型读到的每个字都有用：

- 表格改写成「键：值」，剧情表格改写成「角色：台词」。爆破、极限推进等模式的不同数值分别标明模式。
- 技能按「主动技能·守护星芒」这样的小标题归组，三个觉醒和每级强化各占一行。
- 去掉图片、按钮文字、导航、连续重复的行，以及不含设定的小节：更新改动历史、周边、歌词和已停用的超弦爆破模式增幅网络。「含有受损文件链接的页面」是维护标记，不作为排除理由。
- 按小节与行切块，每块不超过约 800 字。长小节拆开后重复一次小标题并注明（续）。

分组 Markdown 供人工审查，和 SQLite 的内容可能不同。资料来自社区，遇到当前赛季的数值争议应先核对带日期的官方公告。

## 更新 BWIKI 快照

来源为 [卡拉彼丘 BWIKI](https://wiki.biligame.com/klbq/)。更新前检查站点使用条款、许可、访问频率和署名要求。遇到访问限制时停止。以下步骤会联网，日常运行和前面的构建均不会触发抓取。

```sh
python -m pip install -r wiki/requirements.txt
python wiki/scripts/mediawiki_to_markdown.py --wiki-url https://wiki.biligame.com/klbq/ --page 星绘 --page 星绘/档案馆 --output-dir wiki/klbq_test
```

先查看测试输出里的中文文件名、分类、标题和表格。抓取完整快照时使用一个新的空目录，保留当前版本以便比较。

```sh
python wiki/scripts/mediawiki_to_markdown.py --wiki-url https://wiki.biligame.com/klbq/ --include-category 分类:内容页面 --no-default-exclude-titles --workers 1 --request-interval 0.35 --output-dir wiki/klbq_new
python wiki/scripts/build_clean_kb.py --source wiki/klbq_new --output wiki/clean_kb/candidate
```

- 抓取默认输出 `wiki/klbq_new/`。`--page` 优先于分类，`--max-pages` 适合抽样。抓取失败时检查退出码和 `failed_pages.log`。`--clean-output` 会删除指定输出目录，避免指向已有快照。
- 确认 `failed=0`，检查新旧页面数量、分类分布、几个角色页面和相对链接。请勿直接覆盖合并两个 `pages/`，否则会残留旧页面。
- 用新导出的 `pages/` 整目录、`index.json` 和导出目录的 `README.md` 一起替换 `wiki/klbq/` 中的对应内容。保留原有编辑器目录。再用默认输入运行离线重建和测试。提交前用 `git status --short` 检查变更范围。

### 可选的旧版七卷导出

```sh
python wiki/scripts/merge_knowledgebase.py
python wiki/scripts/clean_offline_knowledgebase.py
```

前者通过页面标题定位分类入口，默认展开一层链接，剩余页面归入「其他」。核对 [manifest.json](knowledgebase/manifest.json) 的 `total_assigned` 和 `total_pages_in_index`。后者从合并版移除链接，输出到区分大小写的 `wiki/Knowledgebase_offline/`。`--clear-output` 会移除目标目录，通常无需使用。
