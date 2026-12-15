# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The peeks beside the chat, and what keeps them up to date.

:class:`Peeks` is what :class:`~.app.MyceliumApp` is built on: the board and
memory peeks and the stream, the reads behind them, their keys (``ctrl+x b``,
``ctrl+x m``, ``ctrl+x s``) and the intents their widget posts. The app holds the room and the one way
its state changes (:meth:`dispatch`); this says when a peek is read and what
opens or closes one.

Nothing is read per message. Something that may have moved a peek (a notice,
a ping, a memory write) marks it, and the app's tick reads it again: the
board while it's open (closed, only what waits on you, for the count), and
an open page only when its own memory was written.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual import on, work
from textual.app import App

from mycelium.tui import choices
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.palette import of as palette_of
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import MemoryKey, MessageId, Notice, Ping, RoomName
from mycelium.tui.state.navigation import Peek, Trail
from mycelium.tui.state.room import RoomState
from mycelium.tui.ui import intents
from mycelium.tui.ui.screens.pick import PickScreen
from mycelium.tui.ui.screens.room import RoomScreen

if TYPE_CHECKING:
    from mycelium.tui.data.session import Session

#: What each peek is called, for the window.
TITLES = {
    Peek.BOARD: "Board",
    Peek.MEMORY: "Memory",
    Peek.STREAM: "Stream",
    Peek.AGENTS: "Who's here",
    Peek.SCHEDULES: "Schedules",
    Peek.LINKS: "Links",
}


class Peeks(App[None]):
    # What the app keeps, and the peeks read and move.
    session: Session
    state: RoomState
    trail: Trail

    def __init__(self) -> None:
        super().__init__()
        #: Whether something may have moved the board since it was last read.
        self.board_moved = False
        #: Whether the page open in the peek was written since it was read.
        self.page_moved = False
        #: Whether → into the peek came from the chat's messages, not the
        #: draft: where ← goes back to.
        self.back_to_messages = False

    # ── What the app provides

    def dispatch(self, event: ev.Event) -> None:
        raise NotImplementedError

    def redraw(self) -> None:
        raise NotImplementedError

    def land_on(self, message: MessageId) -> None:
        raise NotImplementedError

    @property
    def window(self) -> RoomScreen:
        screen = self.screen_stack[0]
        assert isinstance(screen, RoomScreen)  # noqa: S101 - it's the default screen
        return screen

    @property
    def palette(self) -> Palette:
        return palette_of(dark=self.current_theme.dark)

    # ── What the app tells the peeks

    def peeks_heard(self, event: ev.Event) -> None:
        """An event off the live stream: mark what it may have moved."""
        if moves_board(event):
            self.board_moved = True
        if isinstance(event, ev.MemoryChanged) and _is_open(self.trail, event.key):
            self.page_moved = True

    def peeks_tick(self) -> None:
        """Read again what was marked since the last tick."""
        room = self.state.room
        if self.board_moved:
            self.board_moved = False
            if self.trail.peek is Peek.BOARD:
                self.load_board(room)
            else:
                self.load_waiting(room)
        if self.page_moved:
            self.page_moved = False
            if self.trail.page is not None:
                self.load_page(room, self.trail.page)

    def peeks_opened(self, room: RoomName) -> None:
        """A room was opened: nothing marked carries over, and an open board
        is the new room's."""
        self.board_moved = self.page_moved = False
        if self.trail.peek is Peek.BOARD:
            self.load_board(room)

    # ── Workers

    @work(thread=True, exclusive=True, group="board")
    def load_board(self, room: RoomName) -> None:
        self.call_from_thread(self.dispatch, self.session.board(room))

    @work(thread=True, exclusive=True, group="waiting")
    def load_waiting(self, room: RoomName) -> None:
        event = self.session.waiting(room)
        if event is not None:
            self.call_from_thread(self.dispatch, event)

    @work(thread=True, exclusive=True, group="page")
    def load_page(self, room: RoomName, key: MemoryKey) -> None:
        self.call_from_thread(self.dispatch, self.session.page(room, key))

    @work(thread=True, exclusive=True, group="memories")
    def pick_memory(self, room: RoomName) -> None:
        listed = self.session.memories(room)
        if isinstance(listed, ev.Problem):
            self.call_from_thread(self.dispatch, listed)
            return
        picker = PickScreen("Open a memory", choices.memory_choices(listed), self.palette)
        self.call_from_thread(self.push_screen, picker, self.read_page)

    # ── Opening and closing

    def read_page(self, key: str | None) -> None:
        """Show ``key``'s page in the peek, read afresh."""
        if key is None:
            return
        self.trail = self.trail.reading(MemoryKey(key))
        self.page_moved = False
        self.redraw()
        self.load_page(self.state.room, MemoryKey(key))
        self.window.peek.focus()

    def action_board(self) -> None:
        self.trail = self.trail.toggle(Peek.BOARD)
        self.redraw()
        if self.trail.peek is Peek.BOARD:
            # Read whenever it opens: closed, nothing kept it up to date.
            self.board_moved = False
            self.load_board(self.state.room)
            self.window.peek.focus()
        else:
            self.window.composer.draft.focus()

    def action_memory(self) -> None:
        self.pick_memory(self.state.room)

    def action_stream(self) -> None:
        """The stream needs no read of its own: it's drawn from what the room
        already holds, which the live feed keeps up to date."""
        self.trail = self.trail.toggle(Peek.STREAM)
        self.redraw()
        if self.trail.peek is Peek.STREAM:
            self.window.peek.focus()
        else:
            self.window.composer.draft.focus()

    @on(intents.FocusPeek)
    def to_peek(self, intent: intents.FocusPeek) -> None:
        if self.trail.peek is None:
            return
        self.back_to_messages = intent.from_messages
        self.window.peek.focus()

    @on(intents.FocusChat)
    def to_chat(self) -> None:
        """Back where → came from: the chat's messages, or the draft."""
        if self.back_to_messages:
            self.post_message(intents.FocusTimeline())
        else:
            self.window.composer.draft.focus()

    @on(intents.ClosePeek)
    def close_peek(self) -> None:
        self.trail = self.trail.page_back()
        self.redraw()
        if self.trail.peek is None:
            self.window.composer.draft.focus()

    @on(intents.OpenMemory)
    def opened_memory(self, intent: intents.OpenMemory) -> None:
        self.read_page(intent.key)

    @on(intents.ShowMessage)
    def showed_message(self, intent: intents.ShowMessage) -> None:
        self.trail = self.trail.home()
        self.land_on(intent.message)

    @on(intents.LinkInDraft)
    def linked(self, intent: intents.LinkInDraft) -> None:
        self.into_draft(f"[[{intent.key}]] ")

    def into_draft(self, text: str) -> None:
        """``text`` into the draft where its cursor is, and back to writing."""
        draft = self.window.composer.draft
        draft.insert(text)
        draft.focus()


def moves_board(event: ev.Event) -> bool:
    """Whether ``event`` may have moved the board: a row was written, a task
    was filed, taken or finished (a notice), or a thread moved (a ping)."""
    if isinstance(event, ev.MemoryChanged):
        return True
    return isinstance(event, ev.Arrived) and isinstance(event.entry, Notice | Ping)


def _is_open(trail: Trail, key: MemoryKey | None) -> bool:
    """Whether a write of ``key`` changes the page open in the peek (a write
    that doesn't say which memory might)."""
    return trail.page is not None and key in (None, trail.page)
