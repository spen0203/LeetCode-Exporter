#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Initialize a study-pack folder and a starter URLs.txt file (stdlib only)."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_PACKS_ROOT = ROOT / "study-packs"

URLS_TEMPLATE = """# One LeetCode problem URL per line. Lines starting with # are ignored.
#
# Examples:
# https://leetcode.com/problems/two-sum/
# https://leetcode.com/problems/two-sum/editorial/

"""


def sanitize_slug(raw: str) -> str:
    """Match build_pack.sanitize_pack_slug (keep init_pack free of heavy imports)."""
    raw = raw.strip().lower()
    raw = re.sub(r"[^a-z0-9]+", "-", raw)
    raw = raw.strip("-")
    return raw if raw else "pack"


def resolve_path(path: Path) -> Path:
    path = path.expanduser()
    return path.resolve() if path.is_absolute() else (Path.cwd() / path).resolve()


def looks_like_path(s: str) -> bool:
    return "/" in s or "\\" in s or s.startswith((".", ".."))


def main() -> int:
    argv = sys.argv[1:]
    if not argv:
        print("Usage: python init_pack.py <pack-name>", file=sys.stderr)
        print('  Creates study-packs/<slug>/URLs.txt from a short label.', file=sys.stderr)
        print('  Example: python init_pack.py "Blind 75"', file=sys.stderr)
        print(file=sys.stderr)
        print("Usage: python init_pack.py <path-to-folder>", file=sys.stderr)
        print("  Creates that folder (and parents) and URLs.txt.", file=sys.stderr)
        print(r'  Example: python init_pack.py study-packs\My Pack', file=sys.stderr)
        return 1

    raw = " ".join(argv).strip()
    if looks_like_path(raw):
        pack_dir = resolve_path(Path(raw))
    else:
        slug = sanitize_slug(raw)
        pack_dir = DEFAULT_PACKS_ROOT / slug

    pack_dir.mkdir(parents=True, exist_ok=True)
    urls_path = pack_dir / "URLs.txt"

    if urls_path.is_file():
        print(f"Study pack: {pack_dir}")
        print(f"URLs.txt already exists (delete it first for a fresh template): {urls_path}")
        return 0

    urls_path.write_text(URLS_TEMPLATE, encoding="utf-8")
    print(f"Study pack: {pack_dir}")
    print(
        f"Created {urls_path.name} - add URLs, then run: "
        f'python build_pack.py "{pack_dir}"'
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
