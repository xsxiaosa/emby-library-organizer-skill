---
name: emby-library-organizer
description: >-
  Organize local or NAS video folders into Emby-compliant media libraries with
  standard Movie (<movie>) or TV Show (<tvshow>/<episodedetails>) NFO metadata,
  clean naming, online creator avatar/cover lookup, smart FFmpeg multi-frame
  artwork extraction (poster/fanart/thumb), and full integrity verification.
  Use when the user asks to organize videos for Emby, generate or fix Emby NFO
  files, build covers/thumbnails for non-TMDB/creator/self-hosted collections,
  or choose between Emby scrapers and local NFO workflows.
---

# Emby Library Organizer Skill

Organize messy local or NAS video directories into clean, Emby-ready Movie or TV Show libraries with standard XML `.nfo` files, artwork, dry-run validation, rollback manifests, and full post-run verification.

## When to Use

- Organizing a local or NAS/SMB (`\\host\share\...`) folder of videos for Emby (or Jellyfin/Kodi).
- Generating standard Emby `<movie>` or `<tvshow>` / `<episodedetails>` `.nfo` files—especially for non-TMDB, creator/OnlyFans, course, documentary, or personal collections where online scrapers fail.
- Trying to fetch public creator avatars/covers online and automatically falling back to smart FFmpeg multi-frame screenshot extraction (`poster.jpg`, `fanart.jpg`, `thumb.jpg`).
- Advising the user on existing scrapers (TMDB, MDCx, MetaTube, JavSP, Stash, StrmAssistant) vs. local NFO workflows.

## Prerequisites

- Python 3.10+ (standard library only; no `pip install` required)
- `ffmpeg` and `ffprobe` available in `PATH`

## Standard 5-Step Workflow

### Step 1: Inspect Source & Clarify Mode

1. Scan the target directory (read-only) to count video files, inspect existing subfolder structures, check for existing `.nfo`/`.jpg` assets, and note any filename patterns (`S01E01`, dates, `_hevc`, long paths, duplicates).
2. If the user has not explicitly specified these two decisions, ask concisely before modifying any files:
   - **Library Mode**:
     - **Movie Mode (`movie`)**: One folder per video + `<movie>` NFO + `<set>` collection + `<actor>` grouping (works in Emby Movies and Mixed Content libraries; compatible with standard scraped movies in the same library).
     - **TV Show Mode (`tv`)**: One series folder + `tvshow.nfo` + `Season 01/` + `<episodedetails>` NFOs (collapses a large creator collection into 1 card on the Emby home screen; requires TV Shows or Mixed Content library).
   - **File Handling**:
     - **Reorganize & Normalize** (recommended): Atomic same-volume move into Emby-compliant folders with sanitized names.
     - **In-Place (`--in-place`)**: Keep existing folders and video filenames untouched; only write sidecar `.nfo` and image files next to each video.
3. Read [references/scraper-ecosystem.md](./references/scraper-ecosystem.md) if the user also asks about existing scrapers.

### Step 2: Check Public Online Cover / Avatar (Optional, Safe Fallback)

- For creator collections, attempt polite, non-gated lookup for a clean official portrait/avatar (e.g., official public profile hub or open actor avatar repositories).
- **Never** bypass CAPTCHAs, Cloudflare anti-bot challenges, or login walls.
- If individual episode/movie covers cannot be reliably matched online without watermarks, fall back automatically to FFmpeg smart multi-frame extraction.

### Step 3: Dry-Run & Validate Plan

Always run a `--dry-run` first to probe all videos with `ffprobe` and inspect the full mapping table before touching any media file:

```bash
python scripts/organize_emby.py \
  --root "<TARGET_DIR>" \
  --mode movie \
  --author "<AUTHOR_NAME>" \
  --dry-run
```

Verify from the dry-run output:
- Video count matches the source scan 100%.
- Zero duplicate target folders or target filenames.
- No Windows MAX_PATH risk (keep full path comfortably under 230 chars) and no illegal characters (`<>:"/\|?*`).
- In `movie` mode, **no `S\d+E\d+` pattern leaks** into folder or file names (prevents Emby from misclassifying movies as TV episodes).

### Step 4: Execute Organization, NFO & Smart Artwork

Run with `--execute` (writes `organize_manifest.json` **before** moving any file):

```bash
python scripts/organize_emby.py \
  --root "<TARGET_DIR>" \
  --mode movie \
  --author "<AUTHOR_NAME>" \
  --avatar-url "<OPTIONAL_AVATAR_URL>" \
  --avatar-file "<OPTIONAL_LOCAL_AVATAR_JPG>" \
  --workers 4 \
  --clean-empty \
  --execute
```

Key behaviors enforced by the script:
- Atomic `os.rename` on the same disk/SMB share (instant, zero re-copy).
- Never deletes any video file; `--clean-empty` removes strictly empty legacy directories only.
- Writes UTF-8 XML NFOs with `<lockdata>true</lockdata>` (prevents Emby from overwriting custom metadata with bogus online matches) and real `<fileinfo><streamdetails>` from `ffprobe`.
- Samples 4 interior timestamps (`20% / 38% / 56% / 74%`), ranks candidates by sharpness/detail (JPEG size at fixed resolution & quality) to skip black/fade/blurry frames, and generates distinct `poster.jpg` (2:3 `800x1200`), `fanart.jpg` (16:9 `1280x720`), and `thumb.jpg` (16:9 `1280x720`).

### Step 5: Verify Integrity & Deliver Emby Setup Notes

Always run full post-run verification:

```bash
python scripts/verify_emby.py \
  --root "<TARGET_DIR>" \
  --manifest "<MANIFEST_JSON>" \
  --mode movie \
  --author "<AUTHOR_NAME>"
```

Confirm:
- Video count and **exact total byte size** match the pre-move manifest (`0` bytes lost).
- Every `.nfo` parses as valid UTF-8 XML with the expected root tag (`movie` or `episodedetails`), author, and `<lockdata>true</lockdata>`.
- Every artwork file is a valid non-empty JPEG (`\xff\xd8\xff`).

If anything needs to be undone, run:

```bash
python scripts/rollback_emby.py --manifest "<MANIFEST_JSON>" --dry-run
python scripts/rollback_emby.py --manifest "<MANIFEST_JSON>" --execute
```

Finally, summarize the verification table and provide key Emby library settings from [references/emby-library-setup.md](./references/emby-library-setup.md).

## Hard Safety Rules

1. **Zero media deletion**: Never delete, overwrite, or transcode user video files during organization.
2. **Dry-run before mutate**: Always inspect `--dry-run` output before `--execute`.
3. **Manifest before move**: Always persist `organize_manifest.json` before moving/renaming files so every action is auditable and reversible.
4. **UNC / NAS path safety**: Use `os.path.abspath`, never `Path.resolve()`, on Windows SMB/UNC paths (`\\server\share\...`).
5. **Silent subprocesses**: Always invoke `ffmpeg` / `ffprobe` with `-nostdin` and `CREATE_NO_WINDOW` on Windows.
6. **Lock custom NFOs**: Always include `<lockdata>true</lockdata>` on non-TMDB custom NFOs so Emby refreshes never clobber curated metadata.

## References

- [Emby NFO & Artwork Specification](./references/emby-nfo-spec.md)
- [Emby Library Setup & Troubleshooting](./references/emby-library-setup.md)
- [Media Scraper Ecosystem Guide](./references/scraper-ecosystem.md)
