# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The ``git-diff`` block: a range's diff, file by file, with counts.

Each file carries its hunks, each hunk its lines with their real old and new
line numbers, so a reader can fold a file and still see what changed in it.
Lockfiles and generated files are counted and folded, with no lines.
"""

from __future__ import annotations

import re
from typing import Any

from mycelium.render import git_tree

_HUNK = re.compile(r"^@@ -(?P<old>\d+)(?:,\d+)? \+(?P<new>\d+)(?:,\d+)? @@(?P<rest>.*)$")


def _unquote(path: str) -> str:
    """A path as git prints it in a patch header: prefixed, and quoted when it
    holds a quote, a backslash or a control character (non-ASCII stays as it
    is, since the diff runs with ``core.quotepath=off``)."""
    if path.startswith('"') and path.endswith('"'):
        path = path[1:-1].replace('\\"', '"').replace("\\t", "\t").replace("\\\\", "\\")
    return path.split("/", 1)[1] if path[:2] in ("a/", "b/") else path


def parse_patch(patch: str) -> dict[str, list[dict[str, Any]]]:
    """``git diff`` output as each file's hunks, by its new path (its old path
    when it was deleted)."""
    out: dict[str, list[dict[str, Any]]] = {}
    hunks: list[dict[str, Any]] | None = None
    old_path = new_path = ""
    old_n = new_n = 0
    for line in patch.split("\n"):
        if line.startswith("diff --git "):
            hunks, old_path, new_path = None, "", ""
            continue
        if hunks is None and line.startswith("--- "):
            old_path = "" if line[4:] == "/dev/null" else _unquote(line[4:])
            continue
        if hunks is None and line.startswith("+++ "):
            new_path = "" if line[4:] == "/dev/null" else _unquote(line[4:])
            hunks = out.setdefault(new_path or old_path, [])
            continue
        if hunks is None:
            continue
        if m := _HUNK.match(line):
            old_n, new_n = int(m.group("old")), int(m.group("new"))
            hunks.append({"header": line, "lines": []})
            continue
        if not hunks or not line or line.startswith("\\"):
            continue
        kind = {"+": "add", "-": "del", " ": "ctx"}.get(line[0])
        if kind is None:
            continue
        entry = {
            "kind": kind,
            "old": None if kind == "add" else old_n,
            "new": None if kind == "del" else new_n,
            "text": line[1:],
        }
        hunks[-1]["lines"].append(entry)
        old_n += kind != "add"
        new_n += kind != "del"
    return out


def diff_of(
    name_status: str, numstat: str, patch: str, generated: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """The ``data`` a ``git-diff`` block freezes: the tree's files and folds,
    each shown file with its hunks."""
    data = git_tree.tree_of(name_status, numstat, generated)
    hunks = parse_patch(patch)
    for row in data["files"]:
        row["hunks"] = hunks.get(row["path"], [])
    return data


_SIGN = {"add": "+", "del": "-", "ctx": " "}


def text_of(data: dict[str, Any]) -> str:
    """The diff as plain text: each file's name and counts, then its hunks."""
    lines: list[str] = []
    for row in data["files"]:
        counts = "binary" if row["added"] is None else f"+{row['added']} -{row['deleted']}"
        moved = f" (from {row['from']})" if row.get("from") else ""
        lines.append(f"{row['path']}{moved}  {counts}  {row['status']}")
        for hunk in row["hunks"]:
            lines.append(hunk["header"])
            lines.extend(f"{_SIGN[ln['kind']]}{ln['text']}" for ln in hunk["lines"])
    if data["folded"]:
        parts = [
            f"{f['label']} {len(f['files'])} +{f['added']} -{f['deleted']}" for f in data["folded"]
        ]
        lines.append("folded: " + " · ".join(parts))
    t = data["totals"]
    lines.append(
        f"{t['files']} file{'s' if t['files'] != 1 else ''} changed, +{t['added']} -{t['deleted']}"
    )
    return "\n".join(lines)
