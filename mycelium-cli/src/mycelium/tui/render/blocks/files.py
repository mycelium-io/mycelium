# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A file's row, as a ``git-tree`` and a ``git-diff`` both draw it: its name,
then its change and its count in columns, and a bar when there's room."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from rich.style import Style
from rich.text import Text

from mycelium.tui.render.blocks.frame import count_of
from mycelium.tui.state.blocks.tree import STATUS_WORDS, FileStatus

if TYPE_CHECKING:
    from mycelium.tui.render.palette import Palette

#: The cells a row's bar takes at its longest.
BAR = 10
STATUS_WIDTH = max(len(w) for w in STATUS_WORDS.values())


class Counted(Protocol):
    @property
    def status(self) -> FileStatus: ...
    @property
    def added(self) -> int | None: ...
    @property
    def deleted(self) -> int | None: ...


def count(file: Counted) -> str:
    """A file's lines changed: ``358`` new, ``−40`` gone, else ``+5 −3``;
    ``binary`` for a file git doesn't count in lines."""
    if file.added is None or file.deleted is None:
        return "binary"
    match file.status:
        case FileStatus.ADDED:
            return str(file.added)
        case FileStatus.DELETED:
            return f"−{file.deleted}"
    return count_of(file.added, file.deleted)


def weight(file: Counted) -> int:
    """How many lines a file changed, for its bar; a binary file none."""
    return (file.added or 0) + (file.deleted or 0)


def bar(file: Counted, heaviest: int) -> int:
    """How many cells of :data:`BAR` a file's bar takes, against the
    heaviest file's: at least one for any change."""
    lines = weight(file)
    if lines <= 0 or heaviest <= 0:
        return 0
    return max(1, round(BAR * lines / heaviest))


def columns(file: Counted, count_width: int, p: Palette) -> Text:
    """The change and the count, right-aligned in their columns."""
    out = Text()
    word = STATUS_WORDS[file.status]
    out.append(word.rjust(STATUS_WIDTH), Style(color=status_color(file.status, p)))
    out.append("  " + count(file).rjust(count_width), Style(color=p.dim))
    return out


def status_color(status: FileStatus, p: Palette) -> str:
    match status:
        case FileStatus.ADDED:
            return p.green
        case FileStatus.DELETED:
            return p.red
    return p.faint
