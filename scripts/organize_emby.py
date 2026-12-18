#!/usr/bin/env python3
"""Universal Emby Media Library Organizer (stdlib + ffmpeg/ffprobe only).

Organizes local or NAS/SMB video directories into Emby-compliant Movie (<movie>)
or TV Show (<tvshow> + <episodedetails>) layouts with standard XML NFO files,
smart multi-frame FFmpeg artwork extraction, dry-run validation, and a rollback
manifest written prior to moving any file.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from xml.dom import minidom

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".ts", ".m4v", ".webm", ".wmv", ".flv"}
SUBPROCESS_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DEFAULT_NOISE_SUFFIXES = [
    r"_hevc$",
    r"_x265$",
    r"_h265$",
    r"_av1$",
    r"_iris\d*$",
    r"_4k$",
    r"\.4k\.x265\.?$",
    r"[（(]\s*4K\s*\d*\s*帧?\s*修复?\s*[)）]$",
]


def probe_video(path: str, root: str) -> dict:
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        path,
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=SUBPROCESS_FLAGS,
    )
    info = {
        "path": path,
        "rel_path": os.path.relpath(path, root),
        "filename": os.path.basename(path),
        "size_bytes": os.path.getsize(path),
        "ok": False,
        "duration": 0.0,
        "width": 0,
        "height": 0,
        "vcodec": "",
        "acodec": "",
        "achannels": 0,
    }
    if res.returncode != 0 or not res.stdout.strip():
        info["error"] = res.stderr.strip() or f"ffprobe exit {res.returncode}"
        return info
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError as exc:
        info["error"] = str(exc)
        return info
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    vstream = next((s for s in streams if s.get("codec_type") == "video"), {})
    astream = next((s for s in streams if s.get("codec_type") == "audio"), {})
    info.update(
        {
            "ok": True,
            "duration": float(fmt.get("duration") or vstream.get("duration") or 0.0),
            "width": int(vstream.get("width") or 0),
            "height": int(vstream.get("height") or 0),
            "vcodec": vstream.get("codec_name") or "",
            "acodec": astream.get("codec_name") or "",
            "achannels": int(astream.get("channels") or 0),
        }
    )
    return info


def extract_episode_num(filename: str) -> int | None:
    m = re.search(r"S\d+E(\d+)", filename, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m = re.search(r"(?<![A-Za-z])EP(\d{1,3})(?!\d)", filename, re.IGNORECASE)
    return int(m.group(1)) if m else None


def extract_date(text: str) -> str | None:
    m = re.search(r"(19\d{2}|20\d{2})[-\.](0[1-9]|1[0-2])[-\.](0[1-9]|[12]\d|3[01])", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(?<!\d)(19\d{2}|20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)", text)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(?<!\d)(2[0-6])\.(0[1-9]|1[0-2])\.(0[1-9]|[12]\d|3[01])(?!\d)", text)
    if m:
        return f"20{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def clean_title_and_date(
    filename: str,
    author: str | None,
    strip_regexes: list[str],
) -> tuple[str, str | None, str]:
    stem = os.path.splitext(filename)[0]
    original_stem = re.sub(r"_hevc$", "", stem, flags=re.IGNORECASE).strip()
    date_str = extract_date(original_stem)

    s = original_stem
    # Strip trailing release/transcode suffixes
    for _ in range(4):
        prev = s
        for pat in DEFAULT_NOISE_SUFFIXES:
            s = re.sub(pat, "", s, flags=re.IGNORECASE).strip()
        if s == prev:
            break

    # Apply custom strip regexes
    for pat in strip_regexes:
        s = re.sub(pat, "", s, flags=re.IGNORECASE).strip()

    # Strip leading author / S01E01 markers
    author_pat = re.escape(author) if author else None
    for _ in range(4):
        prev = s
        if author_pat:
            s = re.sub(rf"^(?:\[{author_pat}\]|{author_pat})[\s\._\-]*", "", s, flags=re.IGNORECASE).strip()
        s = re.sub(r"^S\d+E\d+[\s\._\-]*", "", s, flags=re.IGNORECASE).strip()
        if s == prev:
            break

    # Strip leading date if real title remains after it
    s_no_date = re.sub(
        r"^(?:(?:19|20)\d{2}[-\.]?\d{2}[-\.]?\d{2})[\s\._\-]*",
        "",
        s,
    ).strip()
    if s_no_date:
        s = s_no_date
    elif date_str:
        s = date_str

    if author_pat:
        s = re.sub(rf"^{author_pat}[\s\._\-]*", "", s, flags=re.IGNORECASE).strip()

    # Strip any residual SxxExx anywhere so movie mode never leaks episode tokens
    s = re.sub(r"\bS\d+E\d+\b", "", s, flags=re.IGNORECASE).strip()
    s = re.sub(r"^[\s\-_.,，、!！]+", "", s)
    s = re.sub(r"[\s\-_.,，、!！]+$", "", s)
    s = re.sub(r"\s{2,}", " ", s)

    if not s or re.fullmatch(r"\d+", s):
        if author and s:
            s = f"{author} #{s}"
        else:
            s = date_str or original_stem

    return s, date_str, original_stem


def sanitize_fs_name(text: str, max_len: int = 48) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", text)
    s = re.sub(r"\s+", " ", s).strip(" .")
    if len(s) > max_len:
        s = s[:max_len].rstrip(" ._-,，")
    return s or "Untitled"


def build_plan(
    items: list[dict],
    root: str,
    mode: str,
    in_place: bool,
    season: int,
    author: str | None,
    studio: str | None,
    collection: str | None,
    genres: list[str],
    extra_tags: list[str],
    strip_regexes: list[str],
) -> list[dict]:
    def sort_key(item: dict):
        ep = extract_episode_num(item["filename"])
        if ep is not None:
            return (0, ep, item["filename"].lower())
        d = extract_date(item["filename"]) or "9999-99-99"
        return (1, d, item["filename"].lower())

    ordered = sorted(items, key=sort_key)
    used_targets: set[str] = set()
    plan: list[dict] = []

    show_name = sanitize_fs_name(author or os.path.basename(root.rstrip("\\/")) or "Collection", max_len=36)
    season_dir = os.path.join(root, f"Season {season:02d}")
    id_prefix = re.sub(r"[^A-Za-z0-9]+", "", (author or "MEDIA")).upper()[:12] or "MEDIA"

    for idx, item in enumerate(ordered, start=1):
        title, date_str, original_stem = clean_title_and_date(item["filename"], author, strip_regexes)
        ext = os.path.splitext(item["filename"])[1].lower()
        fs_title = sanitize_fs_name(title, max_len=44)

        tags: list[str] = []
        if author:
            tags.append(author)
        if max(item["width"], item["height"]) >= 3000:
            tags.append("4K")
        elif max(item["width"], item["height"]) >= 1900:
            tags.append("1080P")
        for t in extra_tags:
            if t and t not in tags:
                tags.append(t)

        if in_place:
            new_dir = os.path.dirname(item["path"])
            stem = os.path.splitext(item["filename"])[0]
            new_video_path = item["path"]
            new_nfo_path = os.path.join(new_dir, stem + ".nfo")
            poster_path = os.path.join(new_dir, stem + "-poster.jpg")
            fanart_path = os.path.join(new_dir, stem + "-fanart.jpg")
            thumb_path = os.path.join(new_dir, stem + "-thumb.jpg")
            folder_name = os.path.basename(new_dir)
        elif mode == "movie":
            prefix = f"[{sanitize_fs_name(author, max_len=24)}] " if author else ""
            base_name = f"{prefix}{idx:03d} {fs_title}"
            folder_name = base_name
            suffix = 2
            while folder_name.lower() in used_targets:
                folder_name = f"{base_name}_{suffix}"
                suffix += 1
            used_targets.add(folder_name.lower())

            new_dir = os.path.join(root, folder_name)
            new_video_path = os.path.join(new_dir, folder_name + ext)
            new_nfo_path = os.path.join(new_dir, folder_name + ".nfo")
            poster_path = os.path.join(new_dir, "poster.jpg")
            fanart_path = os.path.join(new_dir, "fanart.jpg")
            thumb_path = os.path.join(new_dir, "thumb.jpg")
        else:
            # TV show mode
            base_name = f"{show_name} - S{season:02d}E{idx:02d} - {fs_title}"
            stem = base_name
            suffix = 2
            while stem.lower() in used_targets:
                stem = f"{base_name}_{suffix}"
                suffix += 1
            used_targets.add(stem.lower())

            folder_name = f"Season {season:02d}"
            new_dir = season_dir
            new_video_path = os.path.join(season_dir, stem + ext)
            new_nfo_path = os.path.join(season_dir, stem + ".nfo")
            poster_path = ""
            fanart_path = ""
            thumb_path = os.path.join(season_dir, stem + "-thumb.jpg")

        plan.append(
            {
                "idx": idx,
                "season": season,
                "episode": idx,
                "mode": mode,
                "in_place": in_place,
                "old_path": item["path"],
                "old_rel": item["rel_path"],
                "folder_name": folder_name,
                "new_dir": new_dir,
                "new_video_path": new_video_path,
                "new_nfo_path": new_nfo_path,
                "poster_path": poster_path,
                "fanart_path": fanart_path,
                "thumb_path": thumb_path,
                "title": title,
                "original_title": original_stem,
                "sort_title": f"{author or show_name} {idx:03d}",
                "unique_id": f"{id_prefix}-{idx:03d}",
                "date": date_str,
                "author": author or "",
                "studio": studio or author or "",
                "collection": collection or author or "",
                "genres": list(genres),
                "tags": tags,
                "duration": item["duration"],
                "width": item["width"],
                "height": item["height"],
                "vcodec": item["vcodec"],
                "acodec": item["acodec"],
                "achannels": item["achannels"],
                "size_bytes": item["size_bytes"],
            }
        )
    return plan


def _pretty_xml(root_el: ET.Element) -> str:
    raw = ET.tostring(root_el, encoding="utf-8")
    pretty = minidom.parseString(raw).toprettyxml(indent="  ", encoding="utf-8").decode("utf-8")
    lines = pretty.splitlines()
    if lines and lines[0].startswith("<?xml"):
        lines[0] = '<?xml version="1.0" encoding="utf-8" standalone="yes"?>'
    return "\n".join(lines) + "\n"


def _append_streamdetails(parent: ET.Element, entry: dict) -> None:
    fileinfo = ET.SubElement(parent, "fileinfo")
    sd = ET.SubElement(fileinfo, "streamdetails")
    vid = ET.SubElement(sd, "video")
    ET.SubElement(vid, "codec").text = entry["vcodec"] or "hevc"
    ET.SubElement(vid, "width").text = str(entry["width"])
    ET.SubElement(vid, "height").text = str(entry["height"])
    if entry["height"] > 0:
        ET.SubElement(vid, "aspect").text = f"{entry['width'] / entry['height']:.2f}"
    ET.SubElement(vid, "durationinseconds").text = str(int(round(entry["duration"])))

    if entry["acodec"]:
        aud = ET.SubElement(sd, "audio")
        ET.SubElement(aud, "codec").text = entry["acodec"]
        if entry["achannels"] > 0:
            ET.SubElement(aud, "channels").text = str(entry["achannels"])


def build_movie_nfo(entry: dict, mpaa: str, country: str, avatar_url: str) -> str:
    movie = ET.Element("movie")

    def add(parent, tag, text=None, attrib=None):
        el = ET.SubElement(parent, tag, attrib or {})
        if text is not None:
            el.text = str(text)
        return el

    dur_sec = int(round(entry["duration"]))
    runtime_min = max(1, int(round(entry["duration"] / 60.0))) if dur_sec > 0 else 0
    res_label = f"{entry['width']}x{entry['height']}"
    if max(entry["width"], entry["height"]) >= 3000:
        res_label += " (4K)"

    plot_lines = []
    if entry["author"]:
        plot_lines.append(f"作者：{entry['author']}")
    plot_lines.append(f"编号：{entry['unique_id']}")
    plot_lines.append(f"画质：{res_label} · {(entry['vcodec'] or 'VIDEO').upper()} · 时长 {dur_sec // 60} 分 {dur_sec % 60:02d} 秒")
    if entry["date"]:
        plot_lines.append(f"发布日期：{entry['date']}")
    plot_lines.append(f"原始名称：{entry['original_title']}")

    add(movie, "title", entry["title"])
    add(movie, "originaltitle", entry["original_title"])
    add(movie, "sorttitle", entry["sort_title"])
    add(movie, "plot", "\n".join(plot_lines))
    outline_author = f"作者：{entry['author']} | " if entry["author"] else ""
    add(movie, "outline", f"{outline_author}编号 {entry['unique_id']}")
    if entry["collection"]:
        add(movie, "tagline", f"{entry['collection']} 作品合集")
    if runtime_min > 0:
        add(movie, "runtime", runtime_min)

    if entry["date"]:
        add(movie, "premiered", entry["date"])
        add(movie, "releasedate", entry["date"])
        add(movie, "year", entry["date"][:4])

    if mpaa:
        add(movie, "mpaa", mpaa)
    if entry["studio"]:
        add(movie, "studio", entry["studio"])
    if entry["author"]:
        add(movie, "director", entry["author"])
    if country:
        add(movie, "country", country)

    if entry["collection"]:
        col = add(movie, "set")
        add(col, "name", entry["collection"])
        add(col, "overview", f"{entry['collection']} 个人作品合集")

    for genre in entry["genres"]:
        add(movie, "genre", genre)
    for tag in entry["tags"]:
        add(movie, "tag", tag)

    if entry["author"]:
        actor = add(movie, "actor")
        add(actor, "name", entry["author"])
        add(actor, "role", "创作者 / 主演")
        add(actor, "type", "Actor")
        if avatar_url:
            add(actor, "thumb", avatar_url)

    add(movie, "uniqueid", entry["unique_id"], {"type": "local", "default": "true"})
    _append_streamdetails(movie, entry)
    add(movie, "lockdata", "true")
    return _pretty_xml(movie)


def build_tvshow_nfo(
    show_title: str,
    author: str,
    studio: str,
    genres: list[str],
    tags: list[str],
    mpaa: str,
    country: str,
    avatar_url: str,
    total_episodes: int,
) -> str:
    tv = ET.Element("tvshow")

    def add(parent, tag, text=None, attrib=None):
        el = ET.SubElement(parent, tag, attrib or {})
        if text is not None:
            el.text = str(text)
        return el

    add(tv, "title", show_title)
    add(tv, "originaltitle", show_title)
    add(tv, "plot", f"{show_title} 作品合集，共收录 {total_episodes} 集。")
    if mpaa:
        add(tv, "mpaa", mpaa)
    if studio:
        add(tv, "studio", studio)
    if country:
        add(tv, "country", country)
    for genre in genres:
        add(tv, "genre", genre)
    for tag in tags:
        add(tv, "tag", tag)
    if author:
        actor = add(tv, "actor")
        add(actor, "name", author)
        add(actor, "role", "创作者 / 主演")
        add(actor, "type", "Actor")
        if avatar_url:
            add(actor, "thumb", avatar_url)
    add(tv, "lockdata", "true")
    return _pretty_xml(tv)


def build_episode_nfo(entry: dict, avatar_url: str) -> str:
    ep = ET.Element("episodedetails")

    def add(parent, tag, text=None, attrib=None):
        el = ET.SubElement(parent, tag, attrib or {})
        if text is not None:
            el.text = str(text)
        return el

    dur_sec = int(round(entry["duration"]))
    runtime_min = max(1, int(round(entry["duration"] / 60.0))) if dur_sec > 0 else 0
    res_label = f"{entry['width']}x{entry['height']}"
    if max(entry["width"], entry["height"]) >= 3000:
        res_label += " (4K)"

    plot_lines = [
        f"画质：{res_label} · {(entry['vcodec'] or 'VIDEO').upper()} · 时长 {dur_sec // 60} 分 {dur_sec % 60:02d} 秒",
        f"原始名称：{entry['original_title']}",
    ]
    if entry["author"]:
        plot_lines.insert(0, f"作者：{entry['author']}")

    add(ep, "title", entry["title"])
    add(ep, "season", entry["season"])
    add(ep, "episode", entry["episode"])
    add(ep, "plot", "\n".join(plot_lines))
    if runtime_min > 0:
        add(ep, "runtime", runtime_min)
    if entry["date"]:
        add(ep, "aired", entry["date"])
    if entry["author"]:
        add(ep, "director", entry["author"])
        actor = add(ep, "actor")
        add(actor, "name", entry["author"])
        add(actor, "role", "创作者 / 主演")
        add(actor, "type", "Actor")
        if avatar_url:
            add(actor, "thumb", avatar_url)
    _append_streamdetails(ep, entry)
    add(ep, "lockdata", "true")
    return _pretty_xml(ep)


def run_ffmpeg(args: list[str]) -> bool:
    cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error"] + args
    res = subprocess.run(cmd, capture_output=True, creationflags=SUBPROCESS_FLAGS)
    return res.returncode == 0


def generate_artwork(entry: dict, tmp_root: str) -> tuple[int, bool, str]:
    idx = entry["idx"]
    video_path = entry["new_video_path"]
    dur = max(entry["duration"], 1.0)
    is_portrait = entry["height"] > entry["width"]

    if dur >= 20:
        fracs = [0.20, 0.38, 0.56, 0.74]
    elif dur >= 5:
        fracs = [0.15, 0.35, 0.55, 0.75]
    else:
        fracs = [0.2, 0.5, 0.8]

    work_dir = os.path.join(tmp_root, f"{idx:03d}")
    os.makedirs(work_dir, exist_ok=True)
    candidates: list[tuple[int, float, str]] = []

    try:
        for i, frac in enumerate(fracs):
            ts = max(0.1, min(dur - 0.3, dur * frac))
            cand_path = os.path.join(work_dir, f"cand_{i}.jpg")
            scale_expr = "scale=-2:'min(1920,ih)':flags=lanczos" if is_portrait else "scale='min(1920,iw)':-2:flags=lanczos"
            ok = run_ffmpeg(
                [
                    "-ss",
                    f"{ts:.2f}",
                    "-i",
                    video_path,
                    "-frames:v",
                    "1",
                    "-vf",
                    scale_expr,
                    "-q:v",
                    "2",
                    cand_path,
                ]
            )
            if ok and os.path.isfile(cand_path):
                sz = os.path.getsize(cand_path)
                if sz > 1000:
                    candidates.append((sz, ts, cand_path))

        if not candidates:
            cand_path = os.path.join(work_dir, "cand_fallback.jpg")
            ok = run_ffmpeg(["-i", video_path, "-frames:v", "1", "-q:v", "2", cand_path])
            if ok and os.path.isfile(cand_path) and os.path.getsize(cand_path) > 500:
                candidates.append((os.path.getsize(cand_path), 0.0, cand_path))

        if not candidates:
            return idx, False, "No video frame could be extracted"

        candidates.sort(key=lambda x: x[0], reverse=True)
        src_poster = candidates[0][2]
        src_fanart = candidates[1][2] if len(candidates) >= 2 else src_poster
        src_thumb = candidates[2][2] if len(candidates) >= 3 else src_fanart

        # Landscape 16:9 filter; portrait videos get blurred side fill so subject isn't cropped away
        if is_portrait:
            vf_16x9 = (
                "split[bg][fg];"
                "[bg]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,boxblur=20:5[b];"
                "[fg]scale=-2:720:flags=lanczos[f];"
                "[b][f]overlay=(W-w)/2:(H-h)/2"
            )
        else:
            vf_16x9 = "scale=1280:720:force_original_aspect_ratio=increase:flags=lanczos,crop=1280:720"

        if entry["poster_path"]:
            local_poster = os.path.join(work_dir, "poster.jpg")
            if not run_ffmpeg(
                [
                    "-i",
                    src_poster,
                    "-vf",
                    "scale=800:1200:force_original_aspect_ratio=increase:flags=lanczos,crop=800:1200",
                    "-q:v",
                    "2",
                    local_poster,
                ]
            ):
                return idx, False, "Failed to render poster.jpg"
            shutil.copy2(local_poster, entry["poster_path"])

        if entry["fanart_path"]:
            local_fanart = os.path.join(work_dir, "fanart.jpg")
            if not run_ffmpeg(["-i", src_fanart, "-vf", vf_16x9, "-q:v", "2", local_fanart]):
                return idx, False, "Failed to render fanart.jpg"
            shutil.copy2(local_fanart, entry["fanart_path"])

        if entry["thumb_path"]:
            local_thumb = os.path.join(work_dir, "thumb.jpg")
            if not run_ffmpeg(["-i", src_thumb, "-vf", vf_16x9, "-q:v", "2", local_thumb]):
                return idx, False, "Failed to render thumb.jpg"
            shutil.copy2(local_thumb, entry["thumb_path"])

        return idx, True, f"candidates={len(candidates)}"
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def scan_videos(root: str) -> list[str]:
    videos: list[str] = []
    for dirpath, _, filenames in os.walk(root):
        for fn in filenames:
            ext = os.path.splitext(fn)[1].lower()
            if ext in VIDEO_EXTS:
                videos.append(os.path.join(dirpath, fn))
    videos.sort()
    return videos


def main() -> None:
    parser = argparse.ArgumentParser(description="Organize local or NAS media into Emby NFO library format.")
    parser.add_argument("--root", required=True, help="Target root directory (local path or Windows UNC path)")
    parser.add_argument("--mode", choices=["movie", "tv"], default="movie", help="Emby library mode")
    parser.add_argument("--in-place", action="store_true", help="Keep folders and video names untouched; write sidecar NFO/artwork only")
    parser.add_argument("--season", type=int, default=1, help="Season number for tv mode (default: 1)")
    parser.add_argument("--author", default="", help="Uniform author / actor / director name")
    parser.add_argument("--studio", default="", help="Studio name (defaults to --author)")
    parser.add_argument("--collection", default="", help="Movie <set> collection name (defaults to --author)")
    parser.add_argument("--genre", action="append", default=[], help="Genre tag (repeatable)")
    parser.add_argument("--tag", action="append", default=[], help="Extra <tag> value (repeatable)")
    parser.add_argument("--mpaa", default="", help="Content rating (e.g. PG-13, R, NC-17)")
    parser.add_argument("--country", default="", help="Country / region label")
    parser.add_argument("--avatar-url", default="", help="Public actor avatar URL written to <actor><thumb>")
    parser.add_argument("--avatar-file", default="", help="Local avatar JPEG copied as root folder.jpg/poster.jpg")
    parser.add_argument("--strip-regex", action="append", default=[], help="Extra regex stripped from filenames (repeatable)")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker count for probe & FFmpeg artwork")
    parser.add_argument("--manifest", default="", help="Manifest JSON output path (defaults to ./organize_manifest.json)")
    parser.add_argument("--skip-artwork", action="store_true", help="Generate NFOs without FFmpeg artwork extraction")
    parser.add_argument("--clean-empty", action="store_true", help="Remove strictly empty legacy directories after moving")
    parser.add_argument("--dry-run", action="store_true", help="Preview plan without modifying any files")
    parser.add_argument("--execute", action="store_true", help="Execute organization, NFO creation, and artwork generation")
    args = parser.parse_args()

    # Use os.path.abspath (never Path.resolve) to keep Windows UNC paths safe
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        print(f"[Error] Directory not found: {root}", file=sys.stderr)
        sys.exit(1)

    t0 = time.time()
    videos = scan_videos(root)
    if not videos:
        print(f"[Error] No video files found under: {root}", file=sys.stderr)
        sys.exit(1)

    print(f"[Scan] Found {len(videos)} video files under {root}", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers * 2)) as ex:
        probed = list(ex.map(lambda p: probe_video(p, root), videos))

    failed_probes = [p for p in probed if not p["ok"]]
    if failed_probes:
        print(f"[Error] {len(failed_probes)} video(s) failed ffprobe:", file=sys.stderr)
        for fp in failed_probes[:10]:
            print(f"  - {fp['rel_path']}: {fp.get('error')}", file=sys.stderr)
        sys.exit(1)

    author = args.author.strip() or None
    plan = build_plan(
        items=probed,
        root=root,
        mode=args.mode,
        in_place=args.in_place,
        season=args.season,
        author=author,
        studio=args.studio.strip() or None,
        collection=args.collection.strip() or None,
        genres=args.genre,
        extra_tags=args.tag,
        strip_regexes=args.strip_regex,
    )

    # Safety assertions
    max_path_len = max(len(p["new_video_path"]) for p in plan)
    if max_path_len >= 240:
        print(f"[Error] Target path too long ({max_path_len} chars >= 240). Shorten --root or titles.", file=sys.stderr)
        sys.exit(1)
    if args.mode == "movie" and not args.in_place:
        leaks = [p["folder_name"] for p in plan if re.search(r"S\d+E\d+", p["folder_name"], re.I)]
        if leaks:
            print(f"[Error] SxxExx token leaked into movie folders: {leaks[:5]}", file=sys.stderr)
            sys.exit(1)

    if args.dry_run or not args.execute:
        dated = sum(1 for p in plan if p["date"])
        print(
            f"[Dry-Run OK] count={len(plan)}, mode={args.mode}, in_place={args.in_place}, "
            f"dated={dated}, max_path_len={max_path_len}, probe_sec={time.time() - t0:.1f}s"
        )
        for p in plan:
            d = p["date"] or "----"
            rel_new = os.path.relpath(p["new_video_path"], root)
            print(f"{p['idx']:03d} | {d:10s} | {p['width']}x{p['height']:<4d} | {rel_new}  <--  {p['old_rel']}")
        return

    # Save manifest BEFORE moving any file
    manifest_path = os.path.abspath(args.manifest) if args.manifest else os.path.abspath("organize_manifest.json")
    manifest_dir = os.path.dirname(manifest_path)
    if manifest_dir:
        os.makedirs(manifest_dir, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "root": root,
                "mode": args.mode,
                "in_place": args.in_place,
                "season": args.season,
                "author": args.author.strip(),
                "avatar_url": args.avatar_url.strip(),
                "entries": plan,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"[Manifest] Written to {manifest_path}", flush=True)

    # Phase 1: Move videos (if not --in-place) and write NFOs
    t1 = time.time()
    for entry in plan:
        os.makedirs(entry["new_dir"], exist_ok=True)
        src = entry["old_path"]
        dst = entry["new_video_path"]
        if os.path.abspath(src).lower() != os.path.abspath(dst).lower():
            if os.path.exists(dst):
                raise RuntimeError(f"Destination already exists: {dst}")
            os.rename(src, dst)

        if args.mode == "movie":
            xml_text = build_movie_nfo(entry, args.mpaa.strip(), args.country.strip(), args.avatar_url.strip())
        else:
            xml_text = build_episode_nfo(entry, args.avatar_url.strip())

        with open(entry["new_nfo_path"], "w", encoding="utf-8") as f:
            f.write(xml_text)

    if args.mode == "tv":
        show_title = args.author.strip() or os.path.basename(root.rstrip("\\/")) or "Collection"
        tv_xml = build_tvshow_nfo(
            show_title=show_title,
            author=args.author.strip(),
            studio=args.studio.strip() or args.author.strip(),
            genres=args.genre,
            tags=list(dict.fromkeys(([args.author.strip()] if args.author.strip() else []) + args.tag)),
            mpaa=args.mpaa.strip(),
            country=args.country.strip(),
            avatar_url=args.avatar_url.strip(),
            total_episodes=len(plan),
        )
        with open(os.path.join(root, "tvshow.nfo"), "w", encoding="utf-8") as f:
            f.write(tv_xml)

    if args.avatar_file and os.path.isfile(args.avatar_file):
        avatar_prefix = sanitize_fs_name(args.author.strip() or "creator", max_len=24)
        for target_name in ["folder.jpg", "poster.jpg", f"{avatar_prefix}-avatar.jpg"]:
            shutil.copy2(args.avatar_file, os.path.join(root, target_name))

    print(f"[Phase 1] Organized {len(plan)} videos & NFOs in {time.time() - t1:.1f}s", flush=True)

    # Phase 2: Generate smart FFmpeg artwork
    failed_art: list[tuple[int, str]] = []
    if not args.skip_artwork:
        t2 = time.time()
        tmp_root = tempfile.mkdtemp(prefix="emby_art_")
        try:
            ok_art = 0
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
                futs = [ex.submit(generate_artwork, entry, tmp_root) for entry in plan]
                for fut in concurrent.futures.as_completed(futs):
                    idx, ok, msg = fut.result()
                    if ok:
                        ok_art += 1
                        if ok_art % 10 == 0 or ok_art == len(plan):
                            print(f"[Phase 2] Artwork {ok_art}/{len(plan)} ({time.time() - t2:.1f}s)", flush=True)
                    else:
                        failed_art.append((idx, msg))
                        print(f"[Phase 2] FAILED #{idx:03d}: {msg}", flush=True)

            # In TV mode without custom avatar, copy first episode thumb as root fanart/poster fallback
            if args.mode == "tv" and plan:
                first_thumb = plan[0]["thumb_path"]
                if first_thumb and os.path.isfile(first_thumb):
                    root_fanart = os.path.join(root, "fanart.jpg")
                    if not os.path.isfile(root_fanart):
                        shutil.copy2(first_thumb, root_fanart)
                    root_poster = os.path.join(root, "poster.jpg")
                    if not os.path.isfile(root_poster):
                        run_ffmpeg(
                            [
                                "-i",
                                first_thumb,
                                "-vf",
                                "scale=800:1200:force_original_aspect_ratio=increase:flags=lanczos,crop=800:1200",
                                "-q:v",
                                "2",
                                root_poster,
                            ]
                        )
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)

    # Phase 3: Clean strictly empty legacy directories if requested
    removed_dirs = 0
    if args.clean_empty and not args.in_place:
        keep_dirs = {os.path.abspath(p["new_dir"]).lower() for p in plan}
        keep_dirs.add(os.path.abspath(root).lower())
        for dirpath, _, _ in os.walk(root, topdown=False):
            if os.path.abspath(dirpath).lower() in keep_dirs:
                continue
            try:
                if not os.listdir(dirpath):
                    os.rmdir(dirpath)
                    removed_dirs += 1
            except OSError:
                pass

    print(
        f"[Done] total={len(plan)}, artwork_failed={len(failed_art)}, "
        f"removed_empty_dirs={removed_dirs}, elapsed={time.time() - t0:.1f}s",
        flush=True,
    )
    if failed_art:
        sys.exit(1)


if __name__ == "__main__":
    main()
