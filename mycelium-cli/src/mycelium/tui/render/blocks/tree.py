# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A ``git-tree``: folders, then their files, each test under the file it
tests, with the change, the count and a bar in columns that line up; then a
line naming what was folded and the totals."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.console import RenderableType
from rich.style import Style
from rich.text import Text

from mycelium.tui.render.blocks.files import BAR, STATUS_WIDTH, bar, columns, count, weight
from mycelium.tui.render.blocks.frame import count_of, files_word, line
from mycelium.tui.render.pieces import from_the_left
from mycelium.tui.state.blocks.tree import Folded, RowKind, Totals, Tree, TreeRow, tree_rows

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.blocks.diff import Diff


def body(tree: Tree, p: Palette) -> list[RenderableType]:
    rows = tree_rows(tree)
    lined = _Columns.of(tree, rows)
    return [line(_TreeLine(row, lined, p), p) for row in rows]


def ending(tree: Tree | Diff) -> list[str]:
    """What closes a tree or a diff: ``folded: lockfiles 1 file +1902 −47``,
    then ``5 files changed +2395 −52``."""
    said = [_folded(f) for f in tree.folded]
    if said:
        said[0] = f"folded: {said[0]}"
    if tree.totals is not None:
        said.append(totals(tree.totals))
    return said


def totals(t: Totals) -> str:
    """``5 files changed +2395 −52``."""
    return f"{files_word(t.files)} changed {count_of(t.added, t.deleted)}".rstrip()


def _folded(folded: Folded) -> str:
    said = [folded.label]
    if folded.files:
        said.append(files_word(len(folded.files)))
    if counted := count_of(folded.added, folded.deleted):
        said.append(counted)
    return " ".join(said)


@dataclass(frozen=True)
class _Columns:
    """What every row of one tree lines up by."""

    #: The most lines any file changed, which a full bar stands for.
    heaviest: int
    #: The widest count, which the count column is set to.
    count_width: int
    #: The widest indented name, which decides whether the bar fits.
    widest: int

    @classmethod
    def of(cls, tree: Tree, rows: list[TreeRow]) -> _Columns:
        return cls(
            heaviest=max((weight(f) for f in tree.files), default=0),
            count_width=max((cell_len(count(f)) for f in tree.files), default=0),
            widest=max(
                (2 * r.depth + cell_len(r.name) for r in rows if r.file is not None), default=0
            ),
        )


class _TreeLine:
    """One row: its name indented by depth, then the change, the count and
    the bar in columns. A narrow peek drops the bar before it cuts a name:
    the bar is drawn only while every name fits beside it."""

    def __init__(self, row: TreeRow, lined: _Columns, p: Palette) -> None:
        self.row, self.lined, self.p = row, lined, p

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        p, row, c = self.p, self.row, self.lined
        width = options.max_width
        indent = "  " * row.depth
        style = Style(color=p.dim if row.kind in (RowKind.FOLDER, RowKind.TEST) else p.fg)
        if (file := row.file) is None:
            # A folder is all name, and its end tells one from another.
            yield Text(indent + from_the_left(row.name, max(1, width - len(indent))), style)
            return
        taken = 2 + STATUS_WIDTH + 2 + c.count_width
        bar_cells = BAR + 2 if width - taken - BAR - 2 >= c.widest else 0
        name_room = max(1, width - taken - bar_cells - len(indent))
        name = Text(row.name, style)
        name.truncate(name_room, overflow="ellipsis")
        out = Text(indent) + name
        out.append(" " * (name_room - name.cell_len + 2))
        out.append_text(columns(file, c.count_width, p))
        if bar_cells:
            out.append("  " + "━" * bar(file, c.heaviest), Style(color=p.accent))
        out.no_wrap = True
        out.overflow = "crop"
        yield out
