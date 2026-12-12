# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The ``git-log`` block: a range's commits, one line each.

Who made a commit is the Mycelium handle in its ``Mycelium-Handle`` trailer
when it has one, since agents commit under one git name; else the git author.
"""

from __future__ import annotations

from typing import Any

TRAILER = "Mycelium-Handle"

#: ``git log --format`` for :func:`parse_log`: fields split by U+001F, commits
#: ended by U+001E.
FORMAT = f"%H%x1f%h%x1f%s%x1f%an%x1f%aI%x1f%(trailers:key={TRAILER},valueonly,separator=%x2C)%x1e"

#: The most commits a block freezes; the rest are counted.
MAX_COMMITS = 200


def parse_log(output: str) -> dict[str, Any]:
    """``git log --format=FORMAT`` output as the block's ``data``."""
    commits: list[dict[str, Any]] = []
    for record in output.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        sha, short, subject, author, at, handles = (record.split("\x1f") + [""] * 6)[:6]
        handle = handles.split(",")[0].strip().lstrip("@") or None
        commits.append(
            {
                "sha": sha,
                "short": short,
                "subject": subject,
                "author": author,
                "at": at,
                "handle": handle,
            }
        )
    return {"commits": commits[:MAX_COMMITS], "total": len(commits)}


def text_of(data: dict[str, Any]) -> str:
    """The commits as plain text, newest first, one line each."""
    lines = [
        f"{c['short']}  {c['subject']}  {'@' + c['handle'] if c['handle'] else c['author']}"
        for c in data["commits"]
    ]
    more = data["total"] - len(data["commits"])
    if more > 0:
        lines.append(f"and {more} more")
    if not lines:
        lines.append("no commits in this range")
    return "\n".join(lines)
