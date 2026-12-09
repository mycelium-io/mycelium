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

    from mycelium.tui.render.board import Line


class LineView(Static):
    def __init__(self, line: Line) -> None:
        super().__init__(line.drawn, classes="row" if line.selectable else "heading")
        self.line = line


class Peek(VerticalScroll, can_focus=True):
    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.PEEK)

    cursor: reactive[int | None] = reactive(None)

    def __init__(self, *, id: str | None = None) -> None:  # noqa: A002 - Textual's name
        super().__init__(id=id)
        self.lines: tuple[Line, ...] = ()

    def show(self, title: str, lines: Sequence[Line]) -> None:
        """Draw ``lines``; the cursor stays on the row it was on, by position."""
        self.border_title = title
        if tuple(lines) == self.lines:
            return
        self.lines = tuple(lines)
        at = self.cursor
        self.remove_children()
        self.mount_all([LineView(line) for line in lines])
        self.cursor = None
        if at is not None:
            self.call_after_refresh(self._land, at)
        elif self.has_focus:
            # Focused before its rows came (the board is read as it opens).
            self.call_after_refresh(self._land, 0)

    @property
    def views(self) -> list[LineView]:
        return list(self.query(LineView))

    @property
    def stops(self) -> list[int]:
        """The rows the cursor stops on: every one but the headings."""
        return [i for i, line in enumerate(self.lines) if line.selectable]

    def watch_cursor(self, old: int | None, new: int | None) -> None:
        views = self.views
        if old is not None and old < len(views):
            views[old].remove_class("-cursor")
        if new is not None and new < len(views):
            views[new].add_class("-cursor")
            self.scroll_to_widget(views[new], animate=False)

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
        if self.cursor is None or self.cursor >= len(self.lines):
            return
        episode = self.lines[self.cursor].episode
        if episode is not None:
            self.post_message(intents.OpenThread(episode))

    def action_to_draft(self) -> None:
        self.post_message(intents.FocusDraft())

    def action_close(self) -> None:
        self.post_message(intents.ClosePeek())

    def _land(self, at: int) -> None:
        stops = self.stops
        if stops:
            self.cursor = min(stops, key=lambda i: abs(i - at))
