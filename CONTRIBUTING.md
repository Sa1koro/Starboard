# 参与小绘精灵的开发

[项目首页](README.md) · [架构设计](docs/architecture.md) · [Wiki 维护指南](wiki/README.md)

## 工作区

推荐从 `main` 建立独立分支，按功能、修复、数据或文档拆分提交。插件、测试和 Wiki 是同一个 Git 工作区。常用目录与修改范围见下表。

| 目标 | 从哪里开始 | 如何验证 |
|---|---|---|
| 避免误接话、漏接追问 | `xiaohui/social.py`、`attention.py`、`followup.py`、`participation.py` | 对照同一人、换人、换群、换会话、冷却和过期 |
| 主动起草、接图和判断模型 | `xiaohui/chime.py`、`share.py`、`planner.py` | 对照插话、原发言人补充和收回、图注晚到、判断超时、复核不通过。候选什么时候作废见[架构设计](docs/architecture.md#分享热聊和静默) |
| 人格、回答详略 | `persona.json`、`xiaohui/router.py` | 复核简短对话、多轮跟进和认真提问 |
| 公开信息查证 | `xiaohui/retrieval.py` | 测试正常结果、空结果、权限拒绝、超时和隐私过滤 |
| 图注与记忆 | `xiaohui/pictures.py`、`xiaohui/memory.py` | 用模拟事件检查图片关联、短期缓存和群隔离 |
| 卡丘知识更新 | `wiki/notes.json`、`wiki/raw/`、`wiki/scripts/` | 离线重建并导出可读版，用 `git diff wiki/readable` 看数据库改了什么 |
| 提示词长度和缓存 | `xiaohui/prompt.py`、`xiaohui/memory.py`、`main.py` | `python tools/audit_token_budget.py` 与旧提交对比；不要把每轮变化的内容写进系统提示 |
| 插件设置和说明 | `_conf_schema.json`、`xiaohui/settings.py`、`docs/usage.md` | 标题和说明在配置页与使用指南里一字不差，`tests/test_release.py` 会查。标了 `invisible` 的旧键留着，升级和装回旧版都靠它们 |
| 随包扩展 | `extensions/<id>/`、`xiaohui/extensions.py` | 约定见[架构设计](docs/architecture.md#随包扩展)和[设计系统](design/system/README.md#扩展页)。先打包，解压到空目录再加载：直接挂源码目录不会加载扩展 |
| 星空板界面 | `design/system/`、`design/pages/` | `python design/system/bundle.py` 重新生成面板，再用 `tools/panel_preview.py` 看一遍，见[设计系统说明](design/system/README.md#改完以后)。界面变了就用 `tools/panel_shots.py` 重拍[文档配图](docs/assets/README.md) |
| 标志和图标 | `design/logo/index.html` | `python tools/logo_export.py` 导出 `logo.png`、侧栏图标和贴纸，再跑 `design/system/bundle.py`。用法见[命名与设定彩蛋](docs/brand.md)，文件清单见[配图素材](docs/assets/README.md) |
| 官网 | `design/site/` | `python tools/site_build.py` 生成到 `_site/`（这个文件夹不进仓库），打开里面的 `index.html`，宽屏和手机宽度各看一遍。合并进 `main` 以后由 GitHub Actions 重新生成并发布，见[设计系统说明](design/system/README.md#官网)。零件用[设计系统](design/system/README.md)里现成的，文字按[文档怎么写](docs/writing.md)里「活泼」那一档 |
| 朝露公馆和禁书库（RP 特别版） | `extensions/library/`、`design/tavern/`、`docs/tavern.md` | `tests/test_novels.py`，和 `tests/test_plugin_replay.py` 里名字带 `tavern`、`ensemble`、`library` 的几条。说明书有网页和文字两份，规则变了两份都要改，网页那份改完跑 `python design/system/bundle.py`，推到 `rp` 以后官网上的那一页跟着更新 |
| 打包 | `tools/package_plugin.py` | 新增运行文件时同步维护 `FILES`，解压到空目录验证 |

### 分支

- `main` 是公共版。改动从 `main` 开分支，用拉取请求合回去。合并以后，官网会跟着重新生成并发布。
- 只给个别群用的功能做成[随包扩展](docs/architecture.md#随包扩展)，放在单独的长期分支上，用 `git worktree` 给它一个自己的目录。公共版有了更新就合进那条分支，反方向不合。两边都用得上的改动，先进 `main`。这样的分支不发 Release，想用的人切过去自己打包。
- 两个版本的插件 ID 一样，同一个 AstrBot 里只能装一个。互换之前先备份运行数据目录和配置。
- 一个工作目录可能同时有几个人或几个智能体在改。动手前先看 `git status --short --branch`：分支可能换过，没提交的改动可能是别人的。一笔提交只放自己的改动，不还原、不暂存别人的文件。

## 本地检查

从仓库根目录运行，推荐 Python 3.11 或 3.12，SQLite 需支持 FTS5。下列离线测试不需要真实的 AstrBot 后台、QQ 登录或模型 Key。

```sh
python -m unittest discover -s tests -v
python tools/package_plugin.py
git diff --check
```

完整测试在临时目录里从当前快照重建数据库，逐行核对设定、索引和别名，再核对 `wiki/readable/` 与数据库一致。只想跑一个模块时，例如 `python -m unittest discover -s tests -p test_followup.py -v`。已安装 Ruff 时可以运行 `ruff check --select E9,F,I main.py xiaohui tools tests wiki/scripts/build_clean_kb.py wiki/scripts/export_readable.py`。

需要重新抓取时，再按 [Wiki 文档](wiki/README.md) 准备抓取依赖。页面、分类发生变化后，重新生成插件数据库和可读版，核查数据变更。避免把脚本重构和大量页面更新混在同一笔提交中。

## 送审与发布

1. 为问题准备不含真实账号的最小例子。规则测试固定时钟或随机数，工具测试模拟注册和权限条件。行为改动同时更新相关文档。
2. 用 `git status --short`、`git diff --cached --stat` 和 `git diff --cached --check` 检查待提交内容。提交信息建议使用 `feat:`、`fix:`、`data:`、`build:` 或 `docs:` 表明主题。
3. 新写的界面文案和文档按 [术语表](docs/glossary.md) 用词，语气和配图按[文档怎么写](docs/writing.md)。
4. 在单独的测试群验证实际适配器，检查点名、免 @、群图、静默和工具失败后的响应。涉及真实模型和搜索的测试需要事先确认提供商、费用以及可以发送的数据。

### 发一个新版本

正式版发在 [Releases](https://github.com/Sa1koro/Starboard/releases)，README 和官网的下载链接都指着最新的那一个。只有公共版发 Release。

1. 版本号只改 `metadata.yaml`，`/xh_status` 和星空板会自己读。再把 [更新日志](CHANGELOG.md) 顶部的「未发布」改成新版本号，更新首页和使用指南里的版本示例；`tests/test_release.py` 会检查这几处是否一致。
2. 用拉取请求合并进 `main`。官网会跟着重新发布，版本号和安装包的名字是生成时填的。
3. 合并以后马上在 `main` 上打包，检查 ZIP 内只有一个以插件 ID 命名的目录，再发布。`dist/` 不进仓库。

   ```sh
   python tools/package_plugin.py
   gh release create vX.Y.Z dist/astrbot_plugin_xiaohui_core-vX.Y.Z.zip --target main --title vX.Y.Z --notes-file 说明.md
   ```

4. 说明里先写怎么装、从旧版升级要留意什么，再写这一版改了什么。发完点一遍官网和 README 的下载链接。

## 许可

提交代码即同意以 [AGPL-3.0-or-later](LICENSE) 发布。改动 `wiki/` 下的设定资料或星绘笔记时，按 CC BY-NC-SA 4.0 发布，见 [NOTICE.md](NOTICE.md)。不要提交官方美术素材或游戏字体。

## 数据和隐私

仓库可维护的是设定、代码、脱敏试题和聚合统计。原始群聊、成员档案、真实群号、账号、密钥、日志、后台配置、请求标识及账单留在私有环境。`data/` 中只发布 `strinova_lore.sqlite3`。不要向仓库或发行包复制 AstrBot 的插件运行数据目录。旧版 ZIP 可能包含实例私有文件，分享前请从当前源码重新打包。
