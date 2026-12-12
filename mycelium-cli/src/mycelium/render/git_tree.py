# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The ``git-tree`` block: a range's changed files as a tree.

Files are grouped by their folder, a test sits under the file it tests, and
lockfiles and generated files are folded into one line with their counts, so
a reader sees the change rather than its noise. Everything here reads git's
own output; :func:`tree_of` does no git itself, so it is tested on text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

#: Lockfiles, folded wherever they are.
LOCKFILES = frozenset(
    {
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "uv.lock",
        "poetry.lock",
        "Pipfile.lock",
        "Cargo.lock",
        "Gemfile.lock",
        "go.sum",
        "composer.lock",
    }
)

#: A test file's name, and what's left of it once the test part is taken off.
_TEST_NAME = (
    re.compile(r"^(?P<stem>.+?)(?:\.[a-z]+)*\.(?:test|spec)\.[^.]+$"),
    re.compile(r"^test_(?P<stem>.+)\.py$"),
    re.compile(r"^(?P<stem>.+)_test\.(?:py|go)$"),
)

_STATUS = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "copied",
    "T": "modified",
}


@dataclass
class Changed:
    """One changed file, from ``--name-status`` and ``--numstat``."""

    path: str
    status: str
    added: int | None = None  # None for a binary file
    deleted: int | None = None
    renamed_from: str | None = None
    tests: list[Changed] = field(default_factory=list)

    def row(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "path": self.path,
            "name": PurePosixPath(self.path).name,
            "status": self.status,
            "added": self.added,
            "deleted": self.deleted,
        }
        if self.renamed_from:
            out["from"] = self.renamed_from
        if self.tests:
            out["tests"] = [t.row() for t in self.tests]
        return out


def _fields(text: str) -> list[str]:
    """``-z`` output as its NUL-separated fields."""
    parts = text.split("\0")
    return parts[:-1] if parts and parts[-1] == "" else parts


def parse_name_status(text: str) -> list[Changed]:
    """``git diff --name-status -M -z``: a status, then one path (two for a
    rename or copy)."""
    fields = _fields(text)
    out: list[Changed] = []
    i = 0
    while i < len(fields):
        code = fields[i]
        letter = code[:1]
        if letter in ("R", "C"):
            out.append(
                Changed(path=fields[i + 2], status=_STATUS[letter], renamed_from=fields[i + 1])
            )
            i += 3
        else:
            out.append(Changed(path=fields[i + 1], status=_STATUS.get(letter, "modified")))
            i += 2
    return out


def parse_numstat(text: str) -> dict[str, tuple[int | None, int | None]]:
    """``git diff --numstat -M -z``: added and deleted lines by path (``-`` for
    a binary file). A rename's entry has an empty path, then the old and the
    new one."""
    fields = _fields(text)
    out: dict[str, tuple[int | None, int | None]] = {}
    i = 0
    while i < len(fields):
        added, deleted, path = fields[i].split("\t", 2)
        counts = (None if added == "-" else int(added), None if deleted == "-" else int(deleted))
        if path:
            out[path] = counts
            i += 1
        else:
            out[fields[i + 2]] = counts
            i += 3
    return out


def test_stem(path: str) -> str | None:
    """The name a test file's source would have, or None if it isn't a test."""
    name = PurePosixPath(path).name
    for pattern in _TEST_NAME:
        if m := pattern.match(name):
            return m.group("stem")
    return None


def _stem(path: str) -> str:
    return PurePosixPath(path).name.split(".", 1)[0]


def _place_tests(files: list[Changed]) -> list[Changed]:
    """Each test under the changed file it tests (by name, the same folder
    first), and the rest as they were."""
    sources = [f for f in files if test_stem(f.path) is None]
    kept: list[Changed] = []
    for f in files:
        stem = test_stem(f.path)
        if stem is None:
            kept.append(f)
            continue
        here = str(PurePosixPath(f.path).parent)
        named = [s for s in sources if _stem(s.path) == stem]
        home = next((s for s in named if str(PurePosixPath(s.path).parent) == here), None) or (
            named[0] if named else None
        )
        if home is None:
            kept.append(f)
        else:
            home.tests.append(f)
    return kept


def _fold(files: list[Changed]) -> dict[str, Any]:
    added = sum(f.added or 0 for f in files)
    deleted = sum(f.deleted or 0 for f in files)
    return {"files": [f.row() for f in files], "added": added, "deleted": deleted}


def tree_of(
    name_status: str, numstat: str, generated: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """The tree a ``git-tree`` block freezes, from git's ``-z`` output.

    ``generated`` is the paths git's attributes mark ``linguist-generated``.
    """
    counts = parse_numstat(numstat)
    files = parse_name_status(name_status)
    for f in files:
        f.added, f.deleted = counts.get(f.path, (None, None))

    locks = [f for f in files if PurePosixPath(f.path).name in LOCKFILES]
    made = [f for f in files if f.path in generated and f not in locks]
    shown = [f for f in files if f not in locks and f not in made]

    groups: dict[str, list[Changed]] = {}
    for f in _place_tests(shown):
        parent = str(PurePosixPath(f.path).parent)
        groups.setdefault("" if parent == "." else f"{parent}/", []).append(f)

    every = shown + locks + made
    return {
        "groups": [
            {"dir": folder, "files": [f.row() for f in sorted(members, key=lambda c: c.path)]}
            for folder, members in sorted(groups.items())
        ],
        "folded": {"lockfiles": _fold(locks), "generated": _fold(made)},
        "totals": {
            "files": len(every),
            "added": sum(f.added or 0 for f in every),
            "deleted": sum(f.deleted or 0 for f in every),
        },
    }


def _counts(row: dict[str, Any]) -> str:
    if row["added"] is None:
        return "binary"
    if row["status"] == "added":
        return f"+{row['added']}"
    if row["status"] == "deleted":
        return f"-{row['deleted']}"
    return f"+{row['added']} -{row['deleted']}"


_MARK = {"added": "new", "deleted": "deleted", "renamed": "renamed", "copied": "copied"}


def text_of(tree: dict[str, Any]) -> str:
    """The tree as plain text, for the TUI and the save's digest."""
    lines: list[str] = []
    for group in tree["groups"]:
        indent = "  " if group["dir"] else ""
        if group["dir"]:
            lines.append(group["dir"])
        for row in group["files"]:
            mark = _MARK.get(row["status"], "")
            lines.append(f"{indent}{row['name']}  {_counts(row)}{f'  {mark}' if mark else ''}")
            for test in row.get("tests", []):
                lines.append(f"{indent}  {test['name']}  {_counts(test)}")
    folded = [
        f"{label} {len(part['files'])} file{'s' if len(part['files']) != 1 else ''} "
        f"+{part['added']} -{part['deleted']}"
        for label, part in (
            ("lockfiles", tree["folded"]["lockfiles"]),
            ("generated", tree["folded"]["generated"]),
        )
        if part["files"]
    ]
    if folded:
        lines.append("folded: " + " · ".join(folded))
    t = tree["totals"]
    lines.append(
        f"{t['files']} file{'s' if t['files'] != 1 else ''} changed, +{t['added']} -{t['deleted']}"
    )
    return "\n".join(lines)
