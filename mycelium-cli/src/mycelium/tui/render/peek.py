# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What every peek is drawn as: lines, each saying what it draws and what
it leads to, so the peek widget (:mod:`...ui.widgets.peek`) can move over
any of them the same way."""

from __future__ import annotations

from dataclasses import dataclass

from rich.console import Group, RenderableType
from rich.style import Style
from rich.table import Table
from rich.text import Text

from mycelium.tui.render.palette import Palette
from mycelium.tui.state.blocks.model import BlockRef
from mycelium.tui.state.links import Reference, WebLink
from mycelium.tui.state.model import Episode, Handle, MemoryKey, MessageId


@dataclass(frozen=True)
class Line:
    """One row of a peek."""

    drawn: RenderableType
    #: The thread enter opens in the chat.
    episode: Episode | None = None
    #: Whether the cursor stops on it (a heading doesn't).
    selectable: bool = True
    #: What it is, so the cursor stays on it when the peek is read again.
    key: str | None = None
    #: The memory enter opens in the peek (a link on a page).
    memory: MemoryKey | None = None
    #: The memory it's about, for a ``[[link]]`` to it in the draft: a
    #: board row's task, a page's links.
    names: MemoryKey | None = None
    #: The message in the room's chat enter puts the chat's cursor on.
    message: MessageId | None = None
    #: The member enter offers things to do with (the agents peek).
    member: Handle | None = None
    #: The schedule enter offers things to do with (the schedules peek).
    schedule: str | None = None
    #: The link or reference enter offers to open, copy or trace.
    link: WebLink | Reference | None = None
    #: The block on a memory's page enter offers things to do with.
    block: BlockRef | None = None


def head(title: str, said: Text, palette: Palette, *, closes: str = "esc close") -> Line:
    """A peek's first line: its title and what esc does, then a line under it."""
    p = palette
    top = Table.grid(expand=True)
    top.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    top.add_column(justify="right", no_wrap=True)
    top.add_row(Text(title, Style(color=p.fg, bold=True)), Text(closes, Style(color=p.faint)))
    return Line(Group(top, said), selectable=False)


def heading(label: str, count: int | None, palette: Palette) -> Line:
    """A section's heading, set apart from what's above it."""
    text = Text(label, Style(color=palette.fg, bold=True))
    if count is not None:
        text.append(f"  {count}", Style(color=palette.dim))
    return Line(Group(Text(), text), selectable=False)


def quiet(said: str, palette: Palette) -> Line:
    return Line(Text(said, Style(color=palette.faint)), selectable=False)
