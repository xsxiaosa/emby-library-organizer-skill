#!/usr/bin/env python3
"""Safely roll back video moves recorded in organize_manifest.json.

Never deletes any video file. Optionally removes generated .nfo and artwork
files only when --remove-generated is explicitly passed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="Roll back video moves from organize_manifest.json.")
    parser.add_argument("--manifest", required=True, help="Path to organize_manifest.json")
    parser.add_argument("--remove-generated", action="store_true", help="Also delete generated .nfo and artwork files")
    parser.add_argument("--dry-run", action="store_true", help="Preview rollback without changing files")
    parser.add_argument("--execute", action="store_true", help="Execute rollback")
    args = parser.parse_args()

    with open(args.manifest, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    entries = manifest["entries"] if isinstance(manifest, dict) else manifest
    root = manifest.get("root", "") if isinstance(manifest, dict) else ""

    moves = []
    for e in entries:
        src = e["new_video_path"]
        dst = e["old_path"]
        if os.path.abspath(src).lower() != os.path.abspath(dst).lower():
            moves.append((src, dst, e))

    if args.dry_run or not args.execute:
        print(f"[Dry-Run] Would restore {len(moves)} video(s), remove_generated={args.remove_generated}")
        for src, dst, _ in moves[:20]:
            print(f"  {src}  -->  {dst}")
        if len(moves) > 20:
            print(f"  ... and {len(moves) - 20} more")
        return

    restored = 0
    for src, dst, e in moves:
        if not os.path.isfile(src):
            print(f"[Warn] Missing current file, skipping: {src}", file=sys.stderr)
            continue
        if os.path.exists(dst):
            print(f"[Error] Original path already exists, aborting item: {dst}", file=sys.stderr)
            sys.exit(1)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)
        restored += 1

    removed_gen = 0
    if args.remove_generated:
        for e in entries:
            for key in ("new_nfo_path", "poster_path", "fanart_path", "thumb_path"):
                p = e.get(key)
                if p and os.path.isfile(p):
                    os.remove(p)
                    removed_gen += 1
        if root:
            tv_nfo = os.path.join(root, "tvshow.nfo")
            if os.path.isfile(tv_nfo):
                os.remove(tv_nfo)
                removed_gen += 1

        # Remove strictly empty directories left behind by movie/season folders
        for e in entries:
            d = e.get("new_dir")
            if d and os.path.isdir(d) and os.path.abspath(d).lower() != os.path.abspath(root).lower():
                try:
                    if not os.listdir(d):
                        os.rmdir(d)
                except OSError:
                    pass

    print(f"[Done] Restored {restored}/{len(moves)} video(s), removed_generated={removed_gen}")


if __name__ == "__main__":
    main()
