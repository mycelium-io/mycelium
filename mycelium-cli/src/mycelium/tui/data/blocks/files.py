# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The files of a ``git-tree`` or a ``git-diff``: each with its change and
counts, and a diff's with its hunks."""

from __future__ import annotations

from typing import Any

from mycelium.tui.data.blocks.values import count, items, obj, text
from mycelium.tui.state.blocks.diff import Diff, DiffFile, DiffLine, Hunk, LineKind
from mycelium.tui.state.blocks.tree import FileStatus, Folded, Totals, Tree, TreeFile


def tree(data: dict[str, Any]) -> Tree:
    return Tree(
        files=tuple(f for f in map(_tree_file, items(data.get("files"))) if f is not None),
        folded=tuple(f for f in map(_folded, items(data.get("folded"))) if f is not None),
        totals=totals(data.get("totals")),
    )


def diff(data: dict[str, Any]) -> Diff:
    return Diff(
        files=tuple(f for f in map(_diff_file, items(data.get("files"))) if f is not None),
        totals=totals(data.get("totals")),
        folded=tuple(f for f in map(_folded, items(data.get("folded"))) if f is not None),
    )


def totals(value: Any) -> Totals | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    files = count(found.get("files"))
    if files is None:
        return None
    return Totals(files, count(found.get("added")) or 0, count(found.get("deleted")) or 0)


def _status(value: Any) -> FileStatus | None:  # noqa: ANN401 - room-written JSON
    try:
        return FileStatus(value)
    except ValueError:
        return None


def _tree_file(value: Any) -> TreeFile | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    path, status = text(found.get("path")), _status(found.get("status"))
    if not path or status is None:
        return None
    return TreeFile(
        path=path,
        status=status,
        # Null for a binary file, which git doesn't count in lines.
        added=count(found.get("added")),
        deleted=count(found.get("deleted")),
        test_of=text(found.get("test_of")) or None,
    )


def _folded(value: Any) -> Folded | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    label = text(found.get("label"))
    if not label:
        return None
    return Folded(
        label=label,
        files=tuple(p for p in map(text, items(found.get("files"))) if p),
        added=count(found.get("added")) or 0,
        deleted=count(found.get("deleted")) or 0,
    )


def _diff_file(value: Any) -> DiffFile | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    path, status = text(found.get("path")), _status(found.get("status"))
    if not path or status is None:
        return None
    return DiffFile(
        path=path,
        status=status,
        added=count(found.get("added")),
        deleted=count(found.get("deleted")),
        renamed_from=text(found.get("from")) or None,
        hunks=tuple(h for h in map(_hunk, items(found.get("hunks"))) if h is not None),
    )


def _hunk(value: Any) -> Hunk | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    header = text(found.get("header"))
    if header is None:
        return None
    lines = tuple(n for n in map(_line, items(found.get("lines"))) if n is not None)
    return Hunk(header, lines)


def _line(value: Any) -> DiffLine | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    said = text(found.get("text"))
    try:
        kind = LineKind(found.get("kind"))
    except ValueError:
        return None
    if said is None:
        return None
    return DiffLine(kind, said, count(found.get("old")), count(found.get("new")))
