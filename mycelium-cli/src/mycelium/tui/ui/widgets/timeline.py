# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The chat: rows of a room or a thread, with a cursor to move over them.

:meth:`Timeline.show` takes the rows :mod:`...state.timeline` worked out and
reconciles them by id: a row that arrived at the end is mounted, one that
changed (a reaction, an edit) is redrawn in place, and only a different list
(another room, a thread opened) is drawn afresh. Whether a message is open is
the widget's own business, kept by id across redraws.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual import events
from textual.containers import VerticalScroll
from textual.reactive import reactive
from textual.widgets import Static

from mycelium.tui import keymap
from mycelium.tui.render import rows
from mycelium.tui.render.pieces import height
from mycelium.tui.state.timeline import (
    DayRow,
    MessageRow,
    NoticeRow,
    PingRow,
    RaisedRow,
    Row,
    SavedRow,
)
from mycelium.tui.ui import intents

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.binding import BindingType

    from mycelium.tui.state.model import MessageId


class RowView(Static):
    """One row."""

    def __init__(self, row: Row, look: rows.Look, *, open_: bool, above: Row | None) -> None:
        super().__init__(rows.row(row, look, open_=open_), classes=_classes(row, above))
        self.row, self.look, self.open = row, look, open_
        #: Words lit in the message while its menu has them chosen.
        self.lit: str | None = None

    def redraw(self, row: Row, look: rows.Look, *, open_: bool) -> None:
        if (row, look, open_) == (self.row, self.look, self.open):
            return
        self.row, self.look, self.open = row, look, open_
        self.update(rows.row(row, look, open_=open_, lit=self.lit))

    def folds(self) -> bool:
        """Whether the message is long enough to fold: open, it takes more
        lines than closed."""
        width = self.content_size.width or self.size.width
        console = self.app.console

        def lines(open_: bool) -> int:
            return height(rows.row(self.row, self.look, open_=open_), console, width)

        return lines(open_=True) != lines(open_=False)

    def light(self, lit: str | None) -> None:
        if lit != self.lit:
            self.lit = lit
            self.update(rows.row(self.row, self.look, open_=self.open, lit=lit))


class Timeline(VerticalScroll, can_focus=True):
    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.TIMELINE)

    cursor: reactive[int | None] = reactive(None)
    #: Whether the cursor was put on a row by the app (find, search, a link)
    #: and hasn't been moved since.
    landed = False

    def __init__(self, *, id: str | None = None) -> None:  # noqa: A002 - Textual's name
        super().__init__(id=id)
        self.opened: set[MessageId] = set()
        self.note = Static("", classes="note")

    def compose(self):  # noqa: ANN201 - Textual's ComposeResult
        yield self.note

    def on_mount(self) -> None:
        # At its end, the chat stays there through any change of size (a side
        # panel opening narrows it and its rows rewrap taller), not only when
        # rows are added. Moving up lets go; coming back to the end holds again.
        self.anchor()

    @property
    def views(self) -> list[RowView]:
        return list(self.query(RowView))

    def show(self, drawn: Sequence[Row], look: rows.Look, note: str = "") -> None:
        """Draw ``drawn``, keeping what's already on screen where it can."""
        self.note.update(note)
        self.note.display = bool(note)
        views = self.views
        same = len(views) <= len(drawn) and all(
            v.row.id == r.id for v, r in zip(views, drawn, strict=False)
        )
        if not same:
            self.cursor = None
            for view in views:
                view.remove()
            views = []
        for view, row in zip(views, drawn, strict=False):
            view.redraw(row, look, open_=row.id in self.opened)
        new = [
            RowView(r, look, open_=r.id in self.opened, above=drawn[i - 1] if i else None)
            for i, r in enumerate(drawn)
            if i >= len(views)
        ]
        if not new:
            return
        at_end = not same or self.max_scroll_y - self.scroll_y <= 1
        self.mount_all(new)
        if at_end:
            self.call_after_refresh(self.scroll_end, animate=False)

    def open_all(self) -> None:
        for view in self.views:
            if isinstance(view.row, MessageRow):
                self.opened.add(view.row.id)
                view.redraw(view.row, view.look, open_=True)

    def watch_cursor(self, old: int | None, new: int | None) -> None:
        views = self.views
        if old is not None and old < len(views):
            views[old].remove_class("-cursor")
        if new is not None and new < len(views):
            views[new].add_class("-cursor")
            self.scroll_to_widget(views[new], animate=False)

    def land(self, row_id: str) -> bool:
        """The cursor on the row ``row_id``, if it's drawn: whether it was."""
        for at, view in enumerate(self.views):
            if view.row.id == row_id:
                self.focus()
                self.cursor = at
                self.landed = True
                return True
        return False

    def action_move(self, step: int) -> None:
        """The cursor ``step`` rows on, over any day line: a day is read, not
        stood on. Down past the last message is back to writing."""
        self.landed = False
        stops = [i for i, v in enumerate(self.views) if not isinstance(v.row, DayRow)]
        if not stops:
            if step > 0:
                self.post_message(intents.FocusDraft())
            return
        if self.cursor is None:
            self.cursor = stops[-1]
            return
        here = next((n for n, i in enumerate(stops) if i >= self.cursor), len(stops) - 1)
        if here + step > len(stops) - 1:
            self.cursor = None
            self.post_message(intents.FocusDraft())
            return
        self.cursor = stops[max(0, here + step)]

    def action_activate(self) -> None:
        views = self.views
        if self.cursor is None or self.cursor >= len(views):
            return
        view = views[self.cursor]
        row = view.row
        if isinstance(row, PingRow):
            self.post_message(intents.OpenThread(row.episode))
        elif isinstance(row, MessageRow):
            # Enter opens the message's menu: what it points at, then what
            # can be done with it (folding among them).
            self.post_message(
                intents.OpenMessageMenu(row, folded=(not view.open) if view.folds() else None)
            )
        elif isinstance(row, NoticeRow | RaisedRow | SavedRow):
            self.post_message(intents.OpenStatusMenu(row))

    def fold(self, message: MessageId, *, open_: bool) -> None:
        """Open a folded message, or fold an open one."""
        if open_:
            self.opened.add(message)
        else:
            self.opened.discard(message)
        for view in self.views:
            if isinstance(view.row, MessageRow) and view.row.id == message:
                view.redraw(view.row, view.look, open_=open_)

    def light(self, message: MessageId, lit: str | None) -> None:
        """Light ``lit`` in ``message`` (None for nothing), and nothing elsewhere."""
        for view in self.views:
            mine = isinstance(view.row, MessageRow) and view.row.id == message
            view.light(lit if mine else None)

    def action_to_draft(self) -> None:
        if self.landed:
            # Brought here, not moved here: esc goes back as the view says.
            self.landed = False
            self.post_message(intents.GoBack())
            return
        self.post_message(intents.FocusDraft())

    def action_to_peek(self) -> None:
        self.post_message(intents.FocusPeek(from_messages=True))

    def on_blur(self) -> None:
        self.cursor = None
        self.landed = False

    def on_key(self, event: events.Key) -> None:
        # Typing goes back to the draft, so the cursor never eats a message.
        if event.is_printable and event.character:
            event.stop()
            self.post_message(intents.FocusDraft(event.character))


def _classes(row: Row, above: Row | None) -> str:
    """A message, set apart from what's above unless it continues its sender's
    run; or a one-line row, close under another one-line row."""
    if isinstance(row, DayRow):
        return "day"
    if isinstance(row, MessageRow):
        return "message -continued" if row.continued or isinstance(above, DayRow) else "message"
    return "line -run" if above is not None and not isinstance(above, MessageRow) else "line"
