# Changelog

格式：每个版本按「脚本」「数据」「文档」分类记录。数据更新需写明抓取日期与页数。

## 2026-12-25

### 数据（快照仍为 2026-11-09，902 页）

- 改正星绘笔记「星绘的过去·朝露公馆」的第一句：最后一任家主是她的父亲，依据[《朝露公馆轶闻录》](readable/剧情/剧情故事_朝露公馆轶闻录.md)
- 重建设定库，只有第 23 段变化，仍为 2,307 个片段

## 2026-12-17

### 脚本

- `build_clean_kb.py`：清洗规则重写，页面残留格式不再进入 SQLite
  - 表格改写为「键：值」或「角色：台词」，多模式数值标明模式，技能按小标题归组
  - 去掉重复行、导航、按钮文字、图片和歌词；停用的超弦爆破模式增幅网络存档不再收录
  - 「含有受损文件链接的页面」是维护标记，不再影响页面取舍
  - 切块上限约 800 字，拆开的小节重复小标题并注明（续）
  - 新增别名：星弦甲生 → 星绘，破晓帷幕 → 令

- 新增 `export_readable.py`：从 SQLite 导出可读版，每个页面一个文件，附总览、别名表和未收录页面的原因
- `build_clean_kb.py`：不再生成五份分组 Markdown 预览，候选库改放 `wiki/build/`
- 删除 `merge_knowledgebase.py` 和 `clean_offline_knowledgebase.py`

### 目录

- `klbq/` 改名为 `raw/`，内容不变
- 新增 `readable/`，测试会核对它和随包数据库一致
- 删除 `knowledgebase/` 和 `Knowledgebase_offline/`：两者都是 902 页快照的重复副本，插件不读取。需要时可从 git 历史取回

### 数据（快照仍为 2026-11-09，902 页）

- 重建设定库：306 页保留，596 页跳过，2,307 个片段，106 条别名
- 总字数 142 万 → 112 万

## 2026-11-09

### 脚本

- `mediawiki_to_markdown.py`
  - 文件名改为可读的页面标题（保留中文），重名时追加 `_<pageid>`；
    旧版 478/761 个文件退化为 `<id>_page.md`
  - 修复 `formatversion=2` 下 frontmatter `categories` 始终为空；`index.json` 增加每页分类
  - 默认删除图片、音视频、媒体文件直链、目录、面包屑、编辑/历史/上传等 UI 链接
  - 未抓取页面与站外链接默认只保留文字（`--keep-external-links` 恢复）
  - 链接改写支持重定向（`乌尔比诺` → `角色阵营.md`）
  - 只包着图片、指向条目的链接（如武器图标）保留为文字链接，避免链接图断开
  - 修复跨行链接文字、标题前缺少空行等 Markdown 排版问题
  - frontmatter 改为合法 YAML（JSON 转义），`source` 使用规范条目 URL，正文前增加 `# 标题`
  - 新参数：`--page`、`--remove-selector`、`--keep-images`、`--keep-external-links`
  - 50 页样本测试：体积 2.39 MB → 0.90 MB（-62%），URL 字节 1.23 MB → 4 KB（仅 `source` 行）
- `merge_knowledgebase.py`：种子页面改为按标题查找，不再依赖文件名

### 其他

- `.gitignore` 增加 `.venv/`、`__pycache__/`、`.DS_Store`、`klbq_test*/`、Obsidian `workspace*.json`
- 新增 `CONTRIBUTING.md`（Git 与数据更新规范），重写 `README.md`

### 数据（2026-11-09）

- 用新版脚本全量重新抓取 `分类:内容页面`：902 页，0 失败，正文 10.6 MB，站内链接 4062 条且全部有效
- 重新生成 `knowledgebase/` 与 `Knowledgebase_offline/`：
  公告 192 / 角色 104 / 剧情故事 115 / 地图 29 / 活动 1 / 武器 18 / 其他 443
- 主武器页面经角色页链接展开，归入 `02_characters.md`（与对应角色同文件）

## 2026-03-26

- 首次全量抓取 `分类:内容页面`（761 页），生成 `knowledgebase/` 与 `Knowledgebase_offline/`
