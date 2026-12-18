# Emby Library Organizer Skill

一个面向 **Emby / Jellyfin / Kodi 媒体资料库整理** 的 AI Agent Skill，专注于将杂乱的本地或 NAS/SMB 视频目录，按 Emby 官方 NFO 规范一键整理为标准**独立电影库**或**剧集合集库**，并自动完成元数据探测、片名清洗、公开头像/封面获取、FFmpeg 多点清晰度抽帧、完整性校验与可回滚清单留存。

适用于 **Claude Code、Antigravity、Codex、OpenCode** 等兼容 `SKILL.md` / Agent Skills 规范的 AI 助手。

---

## 核心特性

- **双模式支持**：
  - **电影模式（`movie`）**：一视频一独立目录、标准 `<movie>` NFO、自动写入 `<actor>` / `<director>` / `<studio>` / `<set>` 聚合，彻底移除 `S01E01` 避免混合库误判。
  - **剧集模式（`tv`）**：生成 `tvshow.nfo` + `Season 01/` + 每集 `<episodedetails>` NFO，首页折叠为单张合集卡片。
- **原地 / 规范归档可选**：支持 `--reorganize`（同盘原子移动，百 GB 级 NAS 目录秒完成）或 `--in-place`（不移动不改名，仅原地补充同名 NFO 与封面）。
- **零第三方依赖智能封面**：纯 Python 标准库 + 本机 `ffmpeg` / `ffprobe`；每部视频在 `20% / 38% / 56% / 74%` 内部节点抽帧并按清晰度优选，自动避开黑屏与模糊帧，分别生成 2:3 竖版 `poster.jpg`（800×1200）及不同时间点的 16:9 `fanart.jpg` / `thumb.jpg`（1280×720），同时兼容横屏与竖屏视频。
- **防误覆写与安全兜底**：
  - 自定义 NFO 默认写入 `<lockdata>true</lockdata>`，防止 Emby 扫描时被 TMDB 误覆盖；
  - 移动前先落盘 `organize_manifest.json`，支持 `rollback_emby.py` 一键还原；
  - 整理后通过 `verify_emby.py` 校验视频数量、总字节数零丢失、XML 合法性与每张 JPEG 有效性。
- **NAS / Windows 深度适配**：安全处理 `\\nas-host\share\...` UNC 路径、控制 Windows MAX_PATH 长度、过滤非法字符与静默子进程调用。

---

## 适用平台

| 平台 / 工具 | 入口文件 | 说明 |
|---|---|---|
| Claude Code | `SKILL.md` | 通过 frontmatter `name` / `description` 自动按需加载 |
| Antigravity | `SKILL.md` | 支持 `~/.gemini/config/skills/` 与 `.agents/skills/` 自动发现 |
| Codex | `SKILL.md` + `AGENTS.md` + `agents/openai.yaml` | 兼容 Skill 目录与项目指令 |
| OpenCode / 其他 | `SKILL.md` | 遵循开放 Agent Skills 规范 |

---

## 快速安装

### 方式一：通过 `skills` CLI 安装（推荐）

```bash
npx skills add xsxiaosa/emby-library-organizer-skill -g -y
```

### 方式二：手动克隆到全局 Skills 目录

```bash
git clone https://github.com/xsxiaosa/emby-library-organizer-skill.git ~/.agents/skills/emby-library-organizer
```

Windows 如需同步给 Claude Code / Antigravity / Codex，可创建目录联接（Junction）：

```powershell
New-Item -ItemType Junction -Path "$HOME\.claude\skills\emby-library-organizer" -Target "$HOME\.agents\skills\emby-library-organizer"
New-Item -ItemType Junction -Path "$HOME\.codex\skills\emby-library-organizer" -Target "$HOME\.agents\skills\emby-library-organizer"
```

---

## 目录结构

```text
emby-library-organizer/
├── README.md                          # 本说明文档
├── LICENSE                            # MIT License
├── AGENTS.md                          # 仓库开发与维护约定
├── SKILL.md                           # 核心 Skill 工作流与安全红线
├── agents/
│   └── openai.yaml                    # Codex 界面展示与默认提示配置
├── references/
│   ├── emby-nfo-spec.md               # Emby Movie / TV Show NFO 与图片规范
│   ├── emby-library-setup.md          # Emby 后台资料库配置与排障指南
│   └── scraper-ecosystem.md           # 主流刮削器选型（TMDB / MDCx / MetaTube / Stash 等）
└── scripts/
    ├── organize_emby.py               # 通用整理、NFO 与 FFmpeg 智能封面脚本
    ├── verify_emby.py                 # 全量完整性核验脚本（字节/XML/JPEG）
    └── rollback_emby.py               # 基于 manifest 的安全回滚脚本
```

---

## 脚本直接用法示例

### 1. 预演（Dry-Run，不修改任何文件）

```bash
python scripts/organize_emby.py \
  --root "\\nas-host\media\CreatorCollection" \
  --mode movie \
  --author "CreatorName" \
  --genre "自媒体" --genre "合集" \
  --dry-run
```

### 2. 正式执行整理 + 生成 NFO 与封面

```bash
python scripts/organize_emby.py \
  --root "\\nas-host\media\CreatorCollection" \
  --mode movie \
  --author "CreatorName" \
  --avatar-file "C:\path\to\avatar.jpg" \
  --workers 4 \
  --clean-empty \
  --execute
```

### 3. 全量完整性核验

```bash
python scripts/verify_emby.py \
  --root "\\nas-host\media\CreatorCollection" \
  --manifest "./organize_manifest.json" \
  --mode movie \
  --author "CreatorName"
```

### 4. 安全回滚（如需撤回文件移动）

```bash
python scripts/rollback_emby.py --manifest "./organize_manifest.json" --dry-run
python scripts/rollback_emby.py --manifest "./organize_manifest.json" --execute
```

---

## 依赖要求

- Python 3.10+（仅使用标准库）
- `ffmpeg` 与 `ffprobe` 已加入系统 `PATH`

## License

[MIT](./LICENSE)
