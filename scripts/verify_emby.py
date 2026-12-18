#!/usr/bin/env python3
"""Verify integrity of an Emby library organized by organize_emby.py."""

from __future__ import annotations

import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET


def is_valid_jpeg(path: str) -> bool:
    if not path or not os.path.isfile(path) or os.path.getsize(path) < 1024:
        return False
    with open(path, "rb") as f:
        return f.read(3) == b"\xff\xd8\xff"


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify Emby library videos, NFO XML, and JPEG artwork.")
    parser.add_argument("--root", required=True, help="Organized root directory")
    parser.add_argument("--manifest", required=True, help="Path to organize_manifest.json")
    parser.add_argument("--mode", choices=["movie", "tv"], default="", help="Override expected mode")
    parser.add_argument("--author", default="", help="Expected author/actor name")
    parser.add_argument("--skip-artwork", action="store_true", help="Skip JPEG artwork checks")
    args = parser.parse_args()

    root = os.path.abspath(args.root)
    with open(args.manifest, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    entries = manifest["entries"] if isinstance(manifest, dict) else manifest
    mode = args.mode or (manifest.get("mode", "movie") if isinstance(manifest, dict) else "movie")
    expected_author = args.author.strip() or (manifest.get("author", "") if isinstance(manifest, dict) else "")

    expected_bytes = sum(int(e["size_bytes"]) for e in entries)
    actual_bytes = 0
    videos_ok = 0
    nfo_ok = 0
    poster_ok = 0
    fanart_ok = 0
    thumb_ok = 0
    issues: list[str] = []

    expected_root_tag = "movie" if mode == "movie" else "episodedetails"

    for e in entries:
        vpath = e["new_video_path"]
        npath = e["new_nfo_path"]

        if os.path.isfile(vpath):
            sz = os.path.getsize(vpath)
            actual_bytes += sz
            if sz == int(e["size_bytes"]):
                videos_ok += 1
            else:
                issues.append(f"Size mismatch #{e['idx']:03d}: expected {e['size_bytes']}, got {sz}")
        else:
            issues.append(f"Missing video #{e['idx']:03d}: {vpath}")

        try:
            tree = ET.parse(npath)
            r = tree.getroot()
            assert r.tag == expected_root_tag, f"Expected <{expected_root_tag}>, got <{r.tag}>"
            assert r.findtext("title"), "Empty <title>"
            assert r.findtext("lockdata") == "true", "<lockdata> not true"
            if expected_author:
                assert r.findtext("actor/name") == expected_author, f"Unexpected actor: {r.findtext('actor/name')}"
                if mode == "movie":
                    assert r.findtext("director") == expected_author
            nfo_ok += 1
        except Exception as exc:
            issues.append(f"Invalid NFO #{e['idx']:03d} ({npath}): {exc}")

        if not args.skip_artwork:
            if e.get("poster_path"):
                if is_valid_jpeg(e["poster_path"]):
                    poster_ok += 1
                else:
                    issues.append(f"Invalid poster #{e['idx']:03d}: {e['poster_path']}")
            if e.get("fanart_path"):
                if is_valid_jpeg(e["fanart_path"]):
                    fanart_ok += 1
                else:
                    issues.append(f"Invalid fanart #{e['idx']:03d}: {e['fanart_path']}")
            if e.get("thumb_path"):
                if is_valid_jpeg(e["thumb_path"]):
                    thumb_ok += 1
                else:
                    issues.append(f"Invalid thumb #{e['idx']:03d}: {e['thumb_path']}")

    if mode == "tv":
        tv_nfo = os.path.join(root, "tvshow.nfo")
        try:
            r = ET.parse(tv_nfo).getroot()
            assert r.tag == "tvshow"
            assert r.findtext("lockdata") == "true"
        except Exception as exc:
            issues.append(f"Invalid tvshow.nfo: {exc}")

    total = len(entries)
    bytes_match = actual_bytes == expected_bytes
    print(f"Mode: {mode}")
    print(f"Videos OK: {videos_ok}/{total}")
    print(f"Total bytes match: {bytes_match} ({actual_bytes / (1024**3):.2f} GB)")
    print(f"Valid NFO: {nfo_ok}/{total}")
    if not args.skip_artwork:
        if mode == "movie":
            print(f"Valid poster: {poster_ok}/{total}")
            print(f"Valid fanart: {fanart_ok}/{total}")
        print(f"Valid thumb: {thumb_ok}/{total}")
    print(f"Issues: {len(issues)}")
    for iss in issues[:25]:
        print("  ISSUE:", iss)

    if issues or not bytes_match or videos_ok != total or nfo_ok != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
