# Emby NFO & Artwork Specification

## 1. 模式对比：独立电影（Movie）vs 剧集合集（TV Show）

| 维度 | 独立电影模式（`movie`） | 剧集合集模式（`tv`） |
|---|---|---|
| 适用 Emby 资料库类型 | 电影（Movies）、混合内容（Mixed） | 电视节目（TV Shows）、混合内容（Mixed） |
| 首页展示形态 | 每部视频独立一张海报卡片 | 整个合集折叠为 1 张总海报，点入看分季/分集 |
| 聚合方式 | `<actor>` + `<set>`（合集）+ `<studio>` | 单部剧集 `tvshow.nfo` + `Season XX` |
| 与其他电影混放兼容性 | 高（可与 TMDB/MDCx 电影放同一库） | 仅能放电视节目或混合库 |
| 关键避坑 | **目录与文件名禁止残留 `S01E01`** | 每集文件名需含标准 `S01E01` 标记 |

---

## 2. 独立电影模式目录与图片规范

### 推荐目录结构（一视频一文件夹）
```text
<LibraryRoot>/
├─ folder.jpg                  # 可选：作者/合集目录封面
├─ poster.jpg                  # 可选：作者/合集目录封面
├─ [Author] 001 Title/
│  ├─ [Author] 001 Title.mp4
│  ├─ [Author] 001 Title.nfo   # 根标签 <movie>
│  ├─ poster.jpg               # 2:3 竖版海报（推荐 800x1200）
│  ├─ fanart.jpg               # 16:9 横版背景（推荐 1280x720 或 1920x1080）
│  └─ thumb.jpg                # 16:9 横版缩略图（推荐 1280x720）
└─ ...
```

### 原地模式（`--in-place`，不移动文件）
```text
<AnyDir>/
├─ VideoName.mp4
├─ VideoName.nfo
├─ VideoName-poster.jpg
├─ VideoName-fanart.jpg
└─ VideoName-thumb.jpg
```

### `<movie>` 核心 NFO 字段
```xml
<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<movie>
  <title>清洗后的标题</title>
  <originaltitle>原始文件名</originaltitle>
  <sorttitle>Author 001</sorttitle>
  <plot>多行简介（分辨率、时长、原始名称等）</plot>
  <outline>简短摘要</outline>
  <tagline>Author 作品合集</tagline>
  <runtime>30</runtime>
  <premiered>2024-05-01</premiered>
  <releasedate>2024-05-01</releasedate>
  <year>2024</year>
  <studio>Author</studio>
  <director>Author</director>
  <set>
    <name>Author</name>
    <overview>Author 个人作品合集</overview>
  </set>
  <genre>自媒体</genre>
  <tag>Author</tag>
  <tag>4K</tag>
  <actor>
    <name>Author</name>
    <role>创作者 / 主演</role>
    <type>Actor</type>
    <thumb>https://example.com/avatar.jpg</thumb>
  </actor>
  <uniqueid type="local" default="true">AUTHOR-001</uniqueid>
  <fileinfo>
    <streamdetails>
      <video>
        <codec>hevc</codec>
        <width>3840</width>
        <height>2160</height>
        <aspect>1.78</aspect>
        <durationinseconds>1800</durationinseconds>
      </video>
      <audio>
        <codec>aac</codec>
        <channels>2</channels>
      </audio>
    </streamdetails>
  </fileinfo>
  <lockdata>true</lockdata>
</movie>
```

---

## 3. 剧集合集模式目录与图片规范

### 推荐目录结构
```text
<ShowRoot>/
├─ tvshow.nfo                          # 根标签 <tvshow>
├─ poster.jpg                          # 剧集总海报（2:3 或作者头像）
├─ fanart.jpg                          # 剧集总背景（16:9）
└─ Season 01/
   ├─ Author - S01E01 - Title.mp4
   ├─ Author - S01E01 - Title.nfo      # 根标签 <episodedetails>
   └─ Author - S01E01 - Title-thumb.jpg # 单集 16:9 缩略图
```

### `<tvshow>` 与 `<episodedetails>` 核心字段
- `tvshow.nfo`：包含 `<title>`、`<plot>`、`<studio>`、`<genre>`、`<tag>`、`<actor>`、`<lockdata>true</lockdata>`。
- 每集 `.nfo`：根标签 `<episodedetails>`，包含 `<title>`、`<season>1</season>`、`<episode>1</episode>`、`<aired>YYYY-MM-DD</aired>`、`<runtime>`、`<plot>`、`<actor>`、`<fileinfo>`、`<lockdata>true</lockdata>`。

---

## 4. 关键避坑清单

1. **避免误判为剧集**：在 `movie` 模式下，务必去掉文件夹和文件名中的 `S01E01` / `EP01` / `1x01`。
2. **避免误合并多版本**：在 `movie` 模式下，确保每部视频独占一个子文件夹；否则同目录下前缀相同的多部影片可能被 Emby 误合并为同一部电影的不同清晰度版本。
3. **锁定本地元数据**：自定义/非 TMDB NFO 务必设置 `<lockdata>true</lockdata>`，否则定时刷新可能被联网刮削器覆盖成无关电影。
4. **不伪造发布年份**：文件名不含明确日期时不要拿文件转码修改时间冒充 `<year>`，省略 `<year>`/`<premiered>` 即可。
5. **Windows / NAS 路径安全**：过滤 `<>:"/\|?*` 与结尾点/空格，单层目录/文件基名控制在 50–70 字符以内，确保完整 UNC 路径远低于 Windows 260 字符上限。
