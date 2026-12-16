#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors
"""Keep the stock demo cast and story out of the repo.

The demo's people, rooms and story are Mycelium's own: Beth Mercer, Dan
Hollis, Greg Tillman, Tom Becker and Carol Dunn, in a bus company's
`dependencies`, `timetable` and `backups` rooms. Generated demos tend to drift
back to the same names and the same "checkout double-charges on a double
click" story, so this fails on any tracked file that brings one back.

BANNED_WORDS match as whole words, case-sensitive, so "avery" the handle is
caught and "bravery" isn't. BANNED_PHRASES match anywhere, ignoring case.
EXEMPT names the files allowed to contain them, each with its reason.

    python3 scripts/check_demo_cast.py     # exits 1 on any hit
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

BANNED_WORDS = ["Avery", "avery", "Quinn", "Priya", "Marcus"]

BANNED_PHRASES = [
    "Morgan Reyes",
    "Ada Lindqvist",
    "June Park",
    "Jamie Park",
    "Sam Rivera",
    "Alex Chen",
    "double charge",
    "double-charge",
    "double-tap-one-charge",
    "charged twice",
    "Apple Pay",
    "coffee-shop",
    "coffee shop",
    "/room/checkout",
    "storefront",
    "subscription-pricing",
]

EXEMPT: dict[str, str] = {
    "CHANGELOG.md": "the record of past releases, written as they shipped",
    "scripts/check_demo_cast.py": "this list",
}

WORDS = re.compile(r"\b(?:" + "|".join(map(re.escape, BANNED_WORDS)) + r")\b")
PHRASES = re.compile("|".join(map(re.escape, BANNED_PHRASES)), re.IGNORECASE)


def tracked() -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z"], cwd=REPO_ROOT, capture_output=True, check=True
    ).stdout
    return [p for p in out.decode().split("\0") if p]


def hits(path: str) -> list[str]:
    try:
        text = (REPO_ROOT / path).read_text(encoding="utf-8")
    except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
        return []
    found = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in (*WORDS.finditer(line), *PHRASES.finditer(line)):
            found.append(f"{path}:{n}: {m.group(0)!r}")
    return found


def main() -> int:
    paths = tracked()
    problems = [h for p in paths if p not in EXEMPT for h in hits(p)]
    problems += [
        f"scripts/check_demo_cast.py: EXEMPT names {p}, which isn't tracked; remove it"
        for p in EXEMPT
        if p not in paths
    ]
    for problem in problems:
        print(f"::error::{problem}")
    if problems:
        print(
            f"\n{len(problems)} stock demo name(s) or story line(s). Use the demo's own cast "
            "and rooms (see this script's docstring), or add the file to EXEMPT with the reason."
        )
        return 1
    print(f"{len(paths)} tracked file(s) free of the stock demo cast and story.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
