# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A ``git-diff``: a row per file with its change and counts, and, once the
reader unfolds the block, each hunk's lines with their real numbers, added
lines green and removed ones red."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.console import RenderableType
from rich.style import Style
from rich.text import Text

from mycelium.tui.render.blocks.files import STATUS_WIDTH, columns, count
from mycelium.tui.render.blocks.frame import line, more
from mycelium.tui.render.pieces import Prefixed, from_the_left
from mycelium.tui.state.blocks.diff import Diff, DiffFile, DiffLine, LineKind, line_count

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

    from mycelium.tui.render.palette import Palette

_SIGNS = {LineKind.ADDED: "+", LineKind.REMOVED: "−", LineKind.CONTEXT: " "}


def body(diff: Diff, p: Palette, *, unfolded: bool) -> list[RenderableType]:
    """Each file's row, and its hunks when ``unfolded``; folded, one line
    after the rows says how many lines are kept back."""
    count_width = max((cell_len(count(f)) for f in diff.files), default=0)
    gutter = max(
        (len(str(n.number)) for f in diff.files for h in f.hunks for n in h.lines if n.number),
        default=1,
    )
    out: list[RenderableType] = []
    for file in diff.files:
        out.append(line(_FileRow(file, count_width, p), p))
        if file.renamed_from:
            out.append(line(Text(f"  from {file.renamed_from}", Style(color=p.faint)), p))
        if unfolded:
            out += _hunks(file, gutter, p)
    if not unfolded and (hidden := line_count(diff)):
        out.append(more(hidden, p, "lines folded"))
    return out


def _hunks(file: DiffFile, gutter: int, p: Palette) -> list[RenderableType]:
    out: list[RenderableType] = []
    for hunk in file.hunks:
        out.append(line(Text(hunk.header, Style(color=p.accent2)), p))
        out += [line(_diff_line(n, gutter, p), p) for n in hunk.lines]
    return out


def _diff_line(said: DiffLine, gutter: int, p: Palette) -> RenderableType:
    color = {LineKind.ADDED: p.green, LineKind.REMOVED: p.red}.get(said.kind, p.dim)
    number = str(said.number) if said.number is not None else ""
    first = Text(number.rjust(gutter), Style(color=p.faint))
    first.append(f" {_SIGNS[said.kind]} ", Style(color=color))
    text = Text(
        said.text.expandtabs(4),
        Style(color=color if said.kind is not LineKind.CONTEXT else p.code_fg),
    )
    return Prefixed(text, first, Text(" " * first.cell_len))


class _FileRow:
    """A file's path, cut from the left when it must be, then its change and
    count in columns."""

    def __init__(self, file: DiffFile, count_width: int, p: Palette) -> None:
        self.file, self.count_width, self.p = file, count_width, p

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        taken = 2 + STATUS_WIDTH + 2 + self.count_width
        room = max(1, options.max_width - taken)
        name = from_the_left(self.file.path, room)
        out = Text(name, Style(color=self.p.fg))
        out.append(" " * (room - cell_len(name) + 2))
        out.append_text(columns(self.file, self.count_width, self.p))
        out.no_wrap = True
        out.overflow = "crop"
        yield out
