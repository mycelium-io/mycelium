# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A peek: a view beside the chat, with a cursor over its rows.

It draws the lines the app hands it (:func:`...view.frame`) and says what the
person did with them as intents: open a row's thread in the chat, go back to
writing, close. It holds nothing but where its cursor is.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual.containers import VerticalScroll
from textual.reactive import reactive
from textual.widgets import Static

from mycelium.tui import keymap
from mycelium.tui.ui import intents

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.binding import BindingType

    from mycelium.tui.render.peek import Line


class LineView(Static):
    def __init__(self, line: Line) -> None:
        super().__init__(line.drawn, classes="row" if line.selectable else "heading")
        self.line = line


class Peek(VerticalScroll, can_focus=True):
    """The cursor is the chosen row's key, so it stays on the same task when
    the rows are read again and one lands above it. Where it's drawn is worked
    out from the rows as they arrive, never later, so a key pressed as they
    come is never undone."""

    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.PEEK)

    #: Which row has the cursor, by its place in :attr:`lines`.
    cursor: reactive[int | None] = reactive(None)

    def __init__(self, *, id: str | None = None) -> None:  # noqa: A002 - Textual's name
        super().__init__(id=id)
        self.lines: tuple[Line, ...] = ()

    def show(self, title: str, lines: Sequence[Line]) -> None:
        """Draw ``lines``, the cursor on the row it was on, by key."""
        self.border_title = title
        if tuple(lines) == self.lines:
            return
        chosen = self.chosen
        was = self.cursor
        self.lines = tuple(lines)
        self.remove_children()
        self.mount_all([LineView(line) for line in lines])
        stops = self.stops
        found = next((i for i in stops if chosen and self.lines[i].key == chosen), None)
        if found is None and stops and (was is not None or self.has_focus):
            # Its row went (or it had none yet): the nearest row, or the first.
            found = min(stops, key=lambda i: abs(i - (was or 0)))
        self.set_reactive(Peek.cursor, found)
        self.call_after_refresh(self._paint)

    @property
    def chosen(self) -> str | None:
        """The key of the row the cursor is on."""
        if self.cursor is None or self.cursor >= len(self.lines):
            return None
        return self.lines[self.cursor].key

    @property
    def views(self) -> list[LineView]:
        return list(self.query(LineView))

    @property
    def stops(self) -> list[int]:
        """The rows the cursor stops on: every one but the headings."""
        return [i for i, line in enumerate(self.lines) if line.selectable]

    def watch_cursor(self) -> None:
        self._paint()

    def on_focus(self) -> None:
        if self.cursor is None:
            self.action_move(1)

    def action_move(self, step: int) -> None:
        stops = self.stops
        if not stops:
            return
        if self.cursor is None or self.cursor not in stops:
            self.cursor = stops[0]
            return
        i = stops.index(self.cursor) + step
        self.cursor = stops[max(0, min(len(stops) - 1, i))]

    def action_activate(self) -> None:
        """Enter: a link's page here, or a row's thread in the chat."""
        line = self._at()
        if line is None:
            return
        if line.memory is not None:
            self.post_message(intents.OpenMemory(line.memory))
        elif line.episode is not None:
            self.post_message(intents.OpenThread(line.episode))

    def action_link(self) -> None:
        """A ``[[link]]`` to the row's memory, in the draft."""
        line = self._at()
        if line is not None and line.names is not None:
            self.post_message(intents.LinkInDraft(line.names))

    def _at(self) -> Line | None:
        if self.cursor is None or self.cursor >= len(self.lines):
            return None
        return self.lines[self.cursor]

    def action_to_draft(self) -> None:
        self.post_message(intents.FocusDraft())

    def action_close(self) -> None:
        self.post_message(intents.ClosePeek())

    def _paint(self) -> None:
        """Mark the cursor's row, on whichever rows are mounted."""
        for i, view in enumerate(self.views):
            view.set_class(i == self.cursor, "-cursor")
            if i == self.cursor:
                self.scroll_to_widget(view, animate=False)
