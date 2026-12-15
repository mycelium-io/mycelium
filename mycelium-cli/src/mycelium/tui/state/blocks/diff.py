# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A ``git-diff``: each file the change touched, with its hunks.

A file is drawn as its header row (its path, its change and its counts),
and its lines only once the reader unfolds the block, since a diff can run
to thousands of lines.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from mycelium.tui.state.blocks.tree import FileStatus, Folded, Totals


class LineKind(Enum):
    ADDED = "add"
    REMOVED = "del"
    CONTEXT = "ctx"


@dataclass(frozen=True)
class DiffLine:
    kind: LineKind
    text: str
    #: Its number in the old file and the new; None where it isn't in one.
    old: int | None = None
    new: int | None = None

    @property
    def number(self) -> int | None:
        """The number a reader goes by: the old file's for a removed line,
        the new file's for any other."""
        return self.old if self.kind is LineKind.REMOVED else self.new


@dataclass(frozen=True)
class Hunk:
    #: ``@@ -12,6 +12,9 @@ fn``.
    header: str
    lines: tuple[DiffLine, ...] = ()


@dataclass(frozen=True)
class DiffFile:
    path: str
    status: FileStatus
    #: Lines added and removed; None for a binary file.
    added: int | None = 0
    deleted: int | None = 0
    #: The old path, on a rename.
    renamed_from: str | None = None
    hunks: tuple[Hunk, ...] = ()


@dataclass(frozen=True)
class Diff:
    files: tuple[DiffFile, ...] = ()
    totals: Totals | None = None
    #: Lockfiles and generated files, counted but not shown.
    folded: tuple[Folded, ...] = ()


def line_count(diff: Diff) -> int:
    """How many lines its hunks hold, headers included."""
    return sum(len(h.lines) + 1 for f in diff.files for h in f.hunks)
