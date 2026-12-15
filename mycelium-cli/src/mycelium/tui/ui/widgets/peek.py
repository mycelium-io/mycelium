# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A peek: a view beside the chat, with a cursor over its rows.

It draws the lines the app hands it (:func:`...view.frame`) and says what the
person did with them as intents: open a row's thread in the chat, go back to
writing, close. It holds nothing but where its cursor is.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.text import Text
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
        self.set_class(_one_line(line), "-one-line")

    def redraw(self, line: Line) -> None:
        """Show ``line`` in place of the one it had."""
        self.line = line
        self.set_class(line.selectable, "row")
        self.set_class(not line.selectable, "heading")
        self.set_class(_one_line(line), "-one-line")
        self.update(line.drawn)


def _one_line(line: Line) -> bool:
    """A row drawn as text that mustn't wrap is cut short instead: Textual
    takes that from the widget's style, not from the text."""
    return isinstance(line.drawn, Text) and bool(line.drawn.no_wrap)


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
        #: Whether the newest row is the last (the stream): the cursor starts
        #: there, and stays on the last row as rows arrive under it.
        self.newest_last = False

    def show(self, title: str, lines: Sequence[Line], *, newest_last: bool = False) -> None:
        """Draw ``lines``, the cursor on the row it was on, by key. A row
        that's the same is left as it is, so a stream that grows by a line
        draws only that line."""
        self.border_title = title
        if tuple(lines) == self.lines and newest_last == self.newest_last:
            return
        chosen = self.chosen
        was = self.cursor
        following = newest_last and was is not None and was == (self.stops or [None])[-1]
        old, self.lines, self.newest_last = self.lines, tuple(lines), newest_last
        self._replace(old)
        stops = self.stops
        found = next((i for i in stops if chosen and self.lines[i].key == chosen), None)
        if following and stops:
            found = stops[-1]
        elif found is None and stops and (was is not None or self.has_focus):
            # Its row went (or it had none yet): the nearest row, or the first.
            found = min(stops, key=lambda i: abs(i - (was or 0)))
        self.set_reactive(Peek.cursor, found)
        # Now, on the rows already mounted; again once any new ones are.
        self._paint()
        self.call_after_refresh(self._paint)

    def _replace(self, old: tuple[Line, ...]) -> None:
        """The mounted rows made :attr:`lines`, changing only what changed."""
        views = self.views
        for view, line, before in zip(views, self.lines, old, strict=False):
            if line != before:
                view.redraw(line)
        for view in views[len(self.lines) :]:
            view.remove()
        if len(self.lines) > len(views):
            self.mount_all([LineView(line) for line in self.lines[len(views) :]])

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
        if self.cursor is None and self.newest_last and self.stops:
            self.cursor = self.stops[-1]
        elif self.cursor is None:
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
        """Enter: a link's page here, what to do with a page's block, a row's
        thread in the chat, or a message in the chat."""
        line = self._at()
        if line is None:
            return
        if line.link is not None:
            self.post_message(intents.ChooseLink(line.link))
        elif line.block is not None:
            self.post_message(intents.ChooseBlock(line.block))
        elif line.schedule is not None:
            self.post_message(intents.ChooseSchedule(line.schedule))
        elif line.memory is not None:
            self.post_message(intents.OpenMemory(line.memory))
        elif line.episode is not None:
            self.post_message(intents.OpenThread(line.episode))
        elif line.message is not None:
            self.post_message(intents.ShowMessage(line.message))
        elif line.member is not None:
            self.post_message(intents.ChooseMember(line.member))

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

    def action_to_chat(self) -> None:
        self.post_message(intents.FocusChat())

    def action_close(self) -> None:
        self.post_message(intents.ClosePeek())

    def _paint(self) -> None:
        """Mark the cursor's row, on whichever rows are mounted; with no
        cursor, the newest rows are what's in view."""
        for i, view in enumerate(self.views):
            view.set_class(i == self.cursor, "-cursor")
            if i == self.cursor:
                self.scroll_to_widget(view, animate=False)
        if self.cursor is None and self.newest_last:
            self.scroll_end(animate=False)
