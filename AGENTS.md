# AGENTS.md

## 角色定位

本仓库是 **Emby Library Organizer Skill**，提供面向 Emby / Jellyfin / Kodi 的本地及 NAS 媒体资料库规范整理、NFO 元数据生成、FFmpeg 智能封面抽帧与完整性核验能力。

## 工程与安全红线

1. **零视频丢失**：所有整理与回滚脚本严禁删除或覆写用户的任何视频文件；目录清理仅允许删除严格为空的旧目录。
2. **先 Dry-Run、先落盘 Manifest**：执行文件移动前必须先支持 `--dry-run` 预检，并在实际移动前持久化 `organize_manifest.json` 以便核验与回滚。
3. **零第三方 Python 依赖**：`scripts/*.py` 保持仅依赖 Python 3.10+ 标准库与系统 `ffmpeg`/`ffprobe`，确保开箱即用。
4. **Windows / NAS 路径兼容**：
   - 使用 `os.path.abspath`，禁止对 Windows UNC 网络路径（`\\host\share\...`）调用 `Path.resolve()`。
   - 调用 `ffmpeg`/`ffprobe` 必须带 `-nostdin`，在 Windows 上附加 `subprocess.CREATE_NO_WINDOW`。
   - 规范化后的目录名与文件名必须过滤 Windows 非法字符并控制长度，避免触碰 MAX_PATH。
5. **Emby NFO 规范**：
   - 独立电影模式必须在目录名和文件名中消除 `S\d+E\d+` 特征，防止在混合库中被误识别为剧集。
   - 非公共库自定义 NFO 默认写入 `<lockdata>true</lockdata>`，避免被 Emby 联网刮削覆盖。

## 修改后验证

```bash
python -m py_compile scripts/organize_emby.py scripts/verify_emby.py scripts/rollback_emby.py
```

并使用临时测试视频验证 `movie` / `tv` / `--in-place` 的完整 `organize -> verify -> rollback` 闭环。
