# Emby 媒体刮削器选型指南

不同来源的视频适合完全不同的元数据方案，先判断内容类型再选工具可以少走弯路：

## 1. 标准院线电影 / 剧集 / 动画

- **Emby 内置 TMDB / TVDB**：只要文件夹和文件名按 `片名 (年份)` 或 `剧名/Season 01/剧名 - S01E01` 规范化，Emby 原生刮削即可。
- **TinyMediaManager (TMM)**：桌面端本地刮削与手动精修利器，适合批量校验并生成本地 NFO。
- **MoviePilot**：全自动追剧、订阅、硬链重命名与 Emby 联动工具。

## 2. 带标准番号的影片（日系 / 国产厂牌如 MD / JD / 91KCM 等）

| 工具 | 仓库 | 定位与特点 |
|---|---|---|
| **MDCx / mdcz** | `sqzw-x/mdcx` / `ShotHeadman/mdcz` | 成熟度最高的本地批量刮削器，多源聚合、自动重命名、生成 Emby 电影 NFO + 海报/剧照，支持主流国产厂牌 |
| **MetaTube** | `metatube-community` | Emby/Jellyfin 原生插件 + 后端服务，支持 AI 人脸裁剪海报与自动翻译 |
| **JavSP** | `Yuukiy/JavSP` | Python 多站点汇总刮削，支持多线程批量产出 NFO 与图片 |
| **EmbyMetaEditor** | `huangmoling/EmbyMetaEditor` | Go 单文件 WebUI，内置国产传媒板块与 `gfriends` 演员头像补全 |

## 3. 无标准番号的内容（OnlyFans / 推特网红 / 个人自媒体 / 课程 / 录屏）

这类内容在 TMDB / JavDB / gfriends 等公共库中通常没有单集记录，传统番号刮削器无法匹配：

- **本地 NFO + 智能抽帧（本 Skill 方案）**：
  - 直接按 Emby 规范建立目录与锁定 NFO（`<lockdata>true</lockdata>`），统一作者/演员/合集字段，配合 FFmpeg 多点清晰度抽帧生成封面，零外部依赖、直接入 Emby。
- **StrmAssistant**（`sjtuross/StrmAssistant`）：
  - Emby 增强插件，内置多线程视频智能截图（避开黑屏/模糊）与演员元数据辅助功能。
- **Stash**（`stashapp/stash`）+ **OF-Scraper**（`datawhores/OF-Scraper`）：
  - 若需要长期按创作者、标签、场景精细管理海量 OnlyFans/自媒体库，Stash 的标签体系比 Emby 更契合；从源头拉取时 OF-Scraper 可一并保留帖子文案、发布日期与缩略图。
