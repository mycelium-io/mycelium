# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A check or a follow-up, drawn as a row the reader acts on with enter.

A check is a box with its text and who it's for; ticked, it says who
ticked it and when. A follow-up is its title and who it's for; filed, it
names the task it was filed as.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from rich.console import Group, RenderableType
from rich.segment import Segment
from rich.style import Style
from rich.text import Text

from mycelium.tui.render.blocks.frame import Joined
from mycelium.tui.render.pieces import Prefixed
from mycelium.tui.render.when import ago
from mycelium.tui.state.blocks.interactive import Check, FollowUp, Interactive

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

    from mycelium.tui.render.palette import Palette


def draw(block: Interactive, palette: Palette, now: datetime | None = None) -> RenderableType:
    match block:
        case Check():
            return _check(block, palette, now)
        case FollowUp():
            return _follow_up(block, palette, now)


def _check(check: Check, p: Palette, now: datetime | None) -> RenderableType:
    ticked = check.ticked
    box = Text("☑ " if ticked else "☐ ", Style(color=p.green if ticked else p.accent))
    text = Text(check.text, Style(color=p.dim if ticked else p.fg))
    rows: list[RenderableType] = [_with_reader(Prefixed(text, box, Text("  ")), check.reader, p)]
    if ticked is not None:
        said = [f"ticked by @{ticked.by}"]
        if now is not None and (when := ago(ticked.at, now)):
            said.append(when)
        rows.append(_after(said, p))
    return Group(*rows)


def _follow_up(follow: FollowUp, p: Palette, now: datetime | None) -> RenderableType:
    filed = follow.filed
    mark = Text("✓ " if filed else "→ ", Style(color=p.green if filed else p.accent))
    title = Text(follow.title, Style(color=p.dim if filed else p.fg))
    rows: list[RenderableType] = [_with_reader(Prefixed(title, mark, Text("  ")), follow.reader, p)]
    if follow.description:
        said = Text(follow.description, Style(color=p.dim))
        rows.append(Prefixed(said, Text("  ")))
    if filed is not None:
        said = [f"filed as {filed.key}"]
        if filed.by:
            said.append(f"by @{filed.by}")
        if now is not None and (when := ago(filed.at, now)):
            said.append(when)
        rows.append(_after(said, p))
    return Group(*rows)


def _after(said: list[str], p: Palette) -> RenderableType:
    """What a reader did, under the block's text, broken between facts."""
    return Prefixed(Joined(said, Style(color=p.faint)), Text("  "))


def _with_reader(body: RenderableType, reader: str | None, p: Palette) -> RenderableType:
    """``body``, with who it's for on its right."""
    if reader is None:
        return body
    return _Right(body, Text(f"for @{reader}", Style(color=p.dim)))


class _Right:
    """``body`` with ``label`` on the right of its first line."""

    def __init__(self, body: RenderableType, label: Text) -> None:
        self.body, self.label = body, label

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        room = max(1, options.max_width - self.label.cell_len - 2)
        drawn = console.render_lines(self.body, options.update_width(room), pad=True)
        for i, segments in enumerate(drawn):
            yield from segments
            if i == 0:
                yield Segment("  ")
                yield from self.label.render(console)
            yield Segment.line()
