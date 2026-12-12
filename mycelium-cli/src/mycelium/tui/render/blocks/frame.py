# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What every frozen block shares: its background, its caption, the line
saying how much is folded, and its byline."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.console import RenderableType
from rich.segment import Segment
from rich.style import Style
from rich.text import Text

from mycelium.tui.render.pieces import Labelled
from mycelium.tui.render.when import ago
from mycelium.tui.state.blocks.model import Block

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

    from mycelium.tui.render.palette import Palette

#: How long a commit is shown, as ``git`` shortens one.
SHORT_HEAD = 7
APART = " · "


def line(body: RenderableType, p: Palette) -> RenderableType:
    """A line of the block on its background."""
    return Backed(body, p.code)


def caption(block: Block, p: Palette) -> RenderableType:
    """``$ <command>`` on the left, the type on the right."""
    command = Text(f"$ {block.command}" if block.command else "", Style(color=p.faint))
    return line(Labelled(command, Text(block.type, Style(color=p.accent))), p)


def more(hidden: int, p: Palette, unit: str = "more lines") -> RenderableType:
    """``⋯ 12 more lines``."""
    said = Text()
    said.append("⋯ ", Style(color=p.accent))
    said.append(f"{hidden} {unit}", Style(color=p.dim))
    return line(said, p)


def quiet(parts: list[str], p: Palette) -> RenderableType:
    """Dim facts joined by `` · ``, never split inside one."""
    return line(Joined(parts, Style(color=p.faint)), p)


def not_rendered(palette: Palette) -> RenderableType:
    """The quiet note under a fence that has no frozen block yet."""
    return line(Text("not rendered yet", Style(color=palette.faint, italic=True)), palette)


def byline(block: Block, now: datetime | None) -> str:
    """``as of d9bc967 · tui/notice-actions · @tui · 2h · exit 0``."""
    return APART.join(facts(block, now))


def facts(block: Block, now: datetime | None) -> list[str]:
    """What the byline says, fact by fact; "frozen at save" when nothing was."""
    f = block.facts
    said: list[str] = []
    if f.head:
        said.append(f"as of {f.head[:SHORT_HEAD]}")
    if f.branch:
        said.append(f.branch)
    if f.dirty:
        said.append("uncommitted changes")
    if f.handle:
        said.append(f"@{f.handle}")
    if now is not None and (when := ago(f.at, now)):
        said.append(when)
    if block.type == "test-run" and f.exit_code is not None:
        said.append(f"exit {f.exit_code}")
    return said or ["frozen at save"]


def count_of(added: int, deleted: int) -> str:
    """``+5 −3``, leaving out a side that's nothing."""
    parts = ([f"+{added}"] if added else []) + ([f"−{deleted}"] if deleted else [])
    return " ".join(parts)


def files_word(n: int) -> str:
    return f"{n} file" if n == 1 else f"{n} files"


def plain_lines(text: str) -> list[str]:
    return text.rstrip("\n").expandtabs(4).split("\n") if text.strip() else []


class Joined:
    """Parts joined by `` · ``, broken onto a new line only between parts, so
    a fact is never split across lines. A part wider than the line wraps."""

    def __init__(self, parts: list[str], style: Style) -> None:
        self.parts, self.style = parts, style

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        lines: list[str] = []
        for part in self.parts:
            joined = f"{lines[-1]}{APART}{part}" if lines else part
            if lines and cell_len(joined) <= options.max_width:
                lines[-1] = joined
            else:
                lines.append(part)
        yield Text("\n".join(lines), self.style)


class Backed:
    """``body`` on ``bg`` the whole width across, one cell in on each side,
    as a code block is: a long line wraps inside it."""

    def __init__(self, body: RenderableType, bg: str) -> None:
        self.body, self.bg = body, Style(bgcolor=bg)

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        inner = options.update_width(max(1, options.max_width - 2))
        for drawn in console.render_lines(self.body, inner, pad=True):
            yield Segment(" ", self.bg)
            for seg in drawn:
                yield Segment(seg.text, (seg.style or Style()) + self.bg)
            yield Segment(" ", self.bg)
            yield Segment.line()
