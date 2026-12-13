# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The ``git-tree`` block: a range's changed files as a tree.

Files are grouped by their folder, a test sits under the file it tests, and
lockfiles and generated files are folded into one line with their counts, so
a reader sees the change rather than its noise. Everything here reads git's
own output; :func:`tree_of` does no git itself, so it is tested on text.

What's frozen is flat (``contracts/render-blocks.json``): each file with its
counts and, for a test, ``test_of`` naming its source. The app and the TUI
build the tree from the paths; :func:`text_of` builds the plain-text one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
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
#: ``.test.``/``.spec.`` and Go's ``_test.go`` sit beside their source.
_TEST_NAME = (
    re.compile(r"^(?P<stem>.+?)(?:\.[a-z]+)*\.(?:test|spec)\.[^.]+$"),
    re.compile(r"^(?P<stem>.+)_test\.go$"),
)
#: Python's test names count only inside a tests folder, since a module can
#: be called ``test_run.py`` and be no test at all.
_PY_TEST_NAME = (
    re.compile(r"^test_(?P<stem>.+)\.py$"),
    re.compile(r"^(?P<stem>.+)_test\.py$"),
)
_TEST_DIRS = frozenset({"tests", "test", "__tests__"})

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
    test_of: str | None = None

    def row(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "path": self.path,
            "status": self.status,
            "added": self.added,
            "deleted": self.deleted,
            "test_of": self.test_of,
        }
        if self.renamed_from:
            out["from"] = self.renamed_from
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
        letter = fields[i][:1]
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
    p = PurePosixPath(path)
    patterns = _TEST_NAME
    if _TEST_DIRS.intersection(p.parts[:-1]):
        patterns = (*_TEST_NAME, *_PY_TEST_NAME)
    for pattern in patterns:
        if m := pattern.match(p.name):
            return m.group("stem")
    return None


def _stem(path: str) -> str:
    return PurePosixPath(path).name.split(".", 1)[0]


def _folder(path: str) -> str:
    parent = str(PurePosixPath(path).parent)
    return "" if parent == "." else f"{parent}/"


def _folders(path: str) -> list[str]:
    """A file's folders, without the ones that only say "tests"."""
    return [p for p in PurePosixPath(path).parts[:-1] if p not in _TEST_DIRS]


def _closeness(test: str, source: str) -> int:
    """How much of their folders a test and a source share: the folders they
    start with in common, plus the ones they end with in common. A test beside
    its source shares them all."""
    a, b = _folders(test), _folders(source)
    head = next(
        (i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b))
    )
    tail = 0
    while tail < min(len(a), len(b)) - head and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    return head + tail


def _place_tests(files: list[Changed]) -> None:
    """Name each test's source: the changed file of the same name whose folder
    is closest to the test's. When two are equally close, the test is left on
    its own rather than put under a guess."""
    sources = [f for f in files if test_stem(f.path) is None]
    for f in files:
        stem = test_stem(f.path)
        if stem is None:
            continue
        named = sorted(
            ((_closeness(f.path, s.path), s.path) for s in sources if _stem(s.path) == stem),
            reverse=True,
        )
        tied = len(named) > 1 and named[0][0] == named[1][0]
        f.test_of = named[0][1] if named and not tied else None


def _fold(label: str, files: list[Changed]) -> dict[str, Any]:
    return {
        "label": label,
        "files": [f.path for f in files],
        "added": sum(f.added or 0 for f in files),
        "deleted": sum(f.deleted or 0 for f in files),
    }


def tree_of(
    name_status: str, numstat: str, generated: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """The ``data`` a ``git-tree`` block freezes, from git's ``-z`` output.

    ``generated`` is the paths git's attributes mark ``linguist-generated``.
    """
    counts = parse_numstat(numstat)
    files = parse_name_status(name_status)
    for f in files:
        f.added, f.deleted = counts.get(f.path, (None, None))

    locks = [f for f in files if PurePosixPath(f.path).name in LOCKFILES]
    made = [f for f in files if f.path in generated and f not in locks]
    shown = sorted((f for f in files if f not in locks and f not in made), key=lambda c: c.path)
    _place_tests(shown)

    return {
        "files": [f.row() for f in shown],
        "folded": [
            _fold(label, part)
            for label, part in (("lockfiles", locks), ("generated", made))
            if part
        ],
        "totals": {
            "files": len(files),
            "added": sum(f.added or 0 for f in files),
            "deleted": sum(f.deleted or 0 for f in files),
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


def _line(row: dict[str, Any], indent: str) -> str:
    mark = _MARK.get(row["status"], "")
    return f"{indent}{PurePosixPath(row['path']).name}  {_counts(row)}{f'  {mark}' if mark else ''}"


def _plural(n: int) -> str:
    return f"{n} file{'s' if n != 1 else ''}"


def text_of(data: dict[str, Any]) -> str:
    """The tree as plain text, for the TUI and the save's digest: files under
    their folder, each test under its source."""
    rows = data["files"]
    tests: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if row["test_of"]:
            tests.setdefault(row["test_of"], []).append(row)
    folders: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not row["test_of"]:
            folders.setdefault(_folder(row["path"]), []).append(row)

    lines: list[str] = []
    for folder in sorted(folders):
        indent = "  " if folder else ""
        if folder:
            lines.append(folder)
        for row in folders[folder]:
            lines.append(_line(row, indent))
            lines.extend(_line(t, indent + "  ") for t in tests.get(row["path"], []))
    if data["folded"]:
        parts = [
            f"{f['label']} {_plural(len(f['files']))} +{f['added']} -{f['deleted']}"
            for f in data["folded"]
        ]
        lines.append("folded: " + " · ".join(parts))
    t = data["totals"]
    lines.append(f"{_plural(t['files'])} changed, +{t['added']} -{t['deleted']}")
    return "\n".join(lines)
