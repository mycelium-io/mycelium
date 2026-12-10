# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Layout pieces Rich doesn't have, shared by the markdown and the rows."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.segment import Segment
from rich.style import Style
from rich.text import Text

if TYPE_CHECKING:
    from collections.abc import Callable

    from rich.console import Console, ConsoleOptions, RenderableType, RenderResult


class Prefixed:
    """``body`` with ``first`` before its first line and ``rest`` (or ``first``
    again) before every other: a list item's marker, a quote's bar, a reply's
    indent."""

    def __init__(self, body: RenderableType, first: Text, rest: Text | None = None) -> None:
        self.body, self.first, self.rest = body, first, rest or first

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        width = max(1, options.max_width - self.first.cell_len)
        lines = console.render_lines(self.body, options.update_width(width), pad=False)
        for i, line in enumerate(lines):
            yield from (self.first if i == 0 else self.rest).render(console)
            yield from line
            yield Segment.line()


class Filled:
    """One line of text on a background the whole width across."""

    def __init__(self, text: Text, bg: str) -> None:
        self.text, self.bg = text, bg

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        text = self.text.copy()
        text.stylize(Style(bgcolor=self.bg))
        text.pad_right(max(0, options.max_width - text.cell_len - 1))
        text.append(" ", Style(bgcolor=self.bg))
        text.truncate(options.max_width)
        yield text


class Rule:
    """A thin horizontal line across, at most ``longest`` cells."""

    def __init__(self, style: Style, longest: int = 60) -> None:
        self.style, self.longest = style, longest

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        yield Text("─" * min(options.max_width, self.longest), self.style)


class Folded:
    """``body`` cut to its first ``lines`` lines, then ``more`` saying how many
    are left. A body one line over isn't cut: the line saying so would take
    as much room as the line it hides."""

    def __init__(self, body: RenderableType, lines: int, more: Callable[[int], Text]) -> None:
        self.body, self.lines, self.more = body, lines, more

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        drawn = console.render_lines(self.body, options, pad=False)
        shown = drawn if len(drawn) <= self.lines + 1 else drawn[: self.lines]
        for line in shown:
            yield from line
            yield Segment.line()
        if len(shown) < len(drawn):
            yield self.more(len(drawn) - len(shown))


def height(body: RenderableType, console: Console, width: int) -> int:
    """How many lines ``body`` takes at ``width``."""
    return len(console.render_lines(body, console.options.update_width(width), pad=False))


def from_the_left(path: str, width: int) -> str:
    """``path`` in ``width`` cells, cut from the left, since its end is the
    part that tells one key from another: whole segments from the end where
    they fit (``…/double-click-test-plan``), else its last characters."""
    if cell_len(path) <= width:
        return path
    if width <= 1:
        return "…"[:width]
    parts = path.split("/")
    for start in range(1, len(parts)):
        tail = "…/" + "/".join(parts[start:])
        if cell_len(tail) <= width:
            return tail
    kept = ""
    for ch in reversed(path):
        if cell_len(ch + kept) > width - 1:
            break
        kept = ch + kept
    return "…" + kept


#: The fewest cells a choice's detail keeps, however long its label.
DETAIL_LEAST = 12
#: The cells between a label and its detail.
APART = 2


class Labelled:
    """A label and its detail on one line: the label gets the room it needs,
    leaving the detail at least :data:`DETAIL_LEAST` cells; the detail has the
    rest, right-aligned and cut from the left (:func:`from_the_left`)."""

    def __init__(self, label: Text, detail: Text) -> None:
        self.label, self.detail = label, detail

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        width = options.max_width
        detail_wants = cell_len(self.detail.plain)
        room = width - min(detail_wants, DETAIL_LEAST) - (APART if detail_wants else 0)
        label = self.label.copy()
        label.truncate(max(1, min(cell_len(label.plain), room)), overflow="ellipsis")
        left = width - cell_len(label.plain) - APART
        detail = Text(from_the_left(self.detail.plain, max(0, left)), self.detail.style)
        gap = width - cell_len(label.plain) - cell_len(detail.plain)
        yield Text.assemble(label, " " * max(0, gap), detail, no_wrap=True)
