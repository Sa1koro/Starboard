# 卡拉彼丘 Wiki 维护指南

[返回小绘精灵](../README.md) · [设定库总览](readable/总览.md) · [历史数据变更](CHANGELOG.md) · [星绘笔记](notes.json)

这里保存小绘设定库的原始资料、可读版和更新脚本。只安装或使用小绘精灵时不用管这里，插件已经带好了数据库。要同步游戏新版本、补剧情、修数值或改别名时再来。

```text
BWIKI ──抓取──▶ raw/ ─┐
                      ├─清洗、切块──▶ ../data/strinova_lore.sqlite3 ──导出──▶ readable/
          notes.json ─┘                    （小绘实际读取）                 （给人看）
```

| 路径 | 内容 | 能不能手改 |
|---|---|---|
| [raw/](raw/) | 原始抓取版：2026-11-09 的 902 页快照。抓取时已去掉图片、导航和站外链接 | 不要，重新抓取会覆盖 |
| [notes.json](notes.json) | 31 条第一人称星绘笔记 | 可以 |
| [readable/](readable/总览.md) | 可读版：从 SQLite 逐段导出，文字和数据库一致 | 不要，重新导出会覆盖 |
| [scripts/](scripts/) | 抓取、建库、导出三个脚本 | 可以 |

## 看数据库里有什么

从 [总览](readable/总览.md) 进入。每个 Wiki 页面一个文件，按数据库里的切块显示，并附原始页面的链接，方便对照清洗前后。

- [星绘笔记](readable/星绘笔记.md)：优先级最高的 31 条主观笔记。
- [别名表](readable/别名表.md)：群友说哪个词会查到哪一页。
- [未收录](readable/未收录.md)：抓到了但没进数据库的页面和原因。

用编辑器或 Obsidian 打开时请选整个 `wiki/` 目录，这样可读版才能跳到原始页。

## 改完资料后重建

以下命令都从**仓库根目录**运行，只用 Python 标准库，不联网。推荐 Python 3.11 或 3.12，SQLite 需支持 FTS5。

```sh
python wiki/scripts/build_clean_kb.py --install
python wiki/scripts/export_readable.py
git diff wiki/readable
python -m unittest discover -s tests -v
python tools/package_plugin.py
```

第一条重建并替换随包数据库，第二条更新可读版，`git diff` 会显示哪些句子变了。漏跑第二条时测试会报错。已经安装的机器人需要换上新包才会更新。

- 建库时会检查页面数量、路径和 SQLite 完整性，通过后才替换数据库。
- 不加 `--install` 只在 `wiki/build/` 生成候选库。想先看效果，可以这样导出：

  ```sh
  python wiki/scripts/export_readable.py --database wiki/build/strinova_lore.sqlite3 --output wiki/readable_new
  ```

- 当前基准是保留 306 页、跳过 596 页，共 2,307 个片段、106 条别名映射。保留的页面里有 1 页清洗后没剩下片段，所以可读版有 305 页。大批页面突然消失时先查原因。

## 在哪里改

- **角色语气和主观回忆**：编辑 [notes.json](notes.json)，每条要有非空的 `title` 和 `body`。这部分检索优先级最高，不要把合理猜测写成官方事实。
- **缺页面或有新版本**：重新抓取快照。只改 `raw/` 里的文件，下次抓取会被覆盖。
- **收录范围、别名和清洗规则**：编辑 [build_clean_kb.py](scripts/build_clean_kb.py) 里的 `EXCLUDED_CATEGORIES`、`EXCLUDED_EXACT_TITLES`、`STRONG_ENTITY_ALIASES` 和 `CONTEXTUAL_ENTITY_ALIASES`。「信」「明」这样的单字需要语境，加别名时也要测普通中文会不会误触发。

公告、声优履历、画廊等分类和大部分玩家投稿不进数据库。进数据库的正文按下面的规则整理：

- 表格改写成「键：值」，剧情表格改写成「角色：台词」。不同模式的数值分别标明模式。
- 技能按「主动技能·守护星芒」这样的小标题归组，三个觉醒和每级强化各占一行。
- 去掉图片、按钮文字、导航、连续重复的行，以及更新改动历史、周边、歌词和已停用的超弦爆破模式增幅网络。「含有受损文件链接的页面」是维护标记，不作为排除理由。
- 按小节和行切块，每块不超过约 800 字。长小节拆开后重复一次小标题并注明（续）。

资料来自社区，对当前赛季的数值有争议时，以带日期的官方公告为准。

## 更新 BWIKI 快照

来源为 [卡拉彼丘 BWIKI](https://wiki.biligame.com/klbq/)。更新前检查站点使用条款、许可、访问频率和署名要求，遇到访问限制时停止。只有下面的步骤会联网。

原站内容采用 CC BY-NC-SA 4.0。本目录的快照、可读版、星绘笔记和重建出的设定库沿用这一许可，署名和改动说明见 [NOTICE.md](../NOTICE.md)。原站许可变了，先更新 NOTICE.md 再发布。

先抓两页，检查中文文件名、分类、标题和表格：

```sh
python -m pip install -r wiki/requirements.txt
python wiki/scripts/mediawiki_to_markdown.py --wiki-url https://wiki.biligame.com/klbq/ --page 星绘 --page 星绘/档案馆 --output-dir wiki/raw_test
```

没问题再抓完整快照到新目录，并试建一次候选库：

```sh
python wiki/scripts/mediawiki_to_markdown.py --wiki-url https://wiki.biligame.com/klbq/ --include-category 分类:内容页面 --no-default-exclude-titles --workers 1 --request-interval 0.35 --output-dir wiki/raw_new
python wiki/scripts/build_clean_kb.py --source wiki/raw_new --output wiki/build/candidate
```

- `--page` 优先于分类，`--max-pages` 适合抽样。抓取失败时检查退出码和 `failed_pages.log`。`--clean-output` 会删除指定的输出目录，不要指向现有快照。
- 确认 `failed=0`，再比较新旧页面数量、分类分布、几个角色页面和相对链接。
- 用 `raw_new/` 的 `pages/` 整个目录、`index.json` 和 `README.md` 替换 `raw/` 里的对应内容。不要把两个 `pages/` 合并，否则会残留旧页面。然后按[改完资料后重建](#改完资料后重建)操作。
- 只抓了几页的测试结果不要用 `--install` 安装。
