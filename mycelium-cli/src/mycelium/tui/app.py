# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium tui``: the app that holds a room's state and keeps the window drawn.

Everything that changes the room is an event (:mod:`.state.events`), and
:meth:`MyceliumApp.dispatch` is the one place one is applied: the reducer
makes the next state and the window is drawn from it (:func:`.view.frame`).
Reads and writes run in worker threads through the :class:`~.data.session.Session`
and hand their events back to the app's thread. Widgets post intents
(:mod:`.ui.intents`) and never touch the state.
"""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from textual import on, work
from textual.app import App

from mycelium.tui import keymap, view
from mycelium.tui.data import feed
from mycelium.tui.render.palette import DARK, Palette
from mycelium.tui.render.palette import of as palette_of
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import Notice, Ping
from mycelium.tui.state.navigation import Peek, ThreadRoute, Trail
from mycelium.tui.state.room import RoomState, draft_taken, reduce
from mycelium.tui.ui import intents
from mycelium.tui.ui.screens.keys import KeysScreen
from mycelium.tui.ui.screens.leader import LeaderScreen
from mycelium.tui.ui.screens.room import RoomScreen
from mycelium.tui.ui.screens.rooms import RoomsScreen
from mycelium.tui.ui.theme import DARK_NAME, LIGHT_NAME, THEMES, variables

if TYPE_CHECKING:
    from collections.abc import Callable

    import httpx
    from textual.binding import BindingType

    from mycelium.tui.data.session import Session
    from mycelium.tui.state.model import Episode, RoomName

#: How often the window is drawn again with nothing new, so someone who
#: stopped working without a word drops off the status line. It's also as
#: often as the board (or, closed, what waits on you) is read again after
#: something moved it, so a busy room costs one read per tick, not per message.
TICK_S = 5.0


class MyceliumApp(App[None]):
    TITLE = "mycelium"
    CSS_PATH = Path(__file__).parent / "ui" / "styles.tcss"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.APP)

    def __init__(
        self,
        session: Session,
        room: RoomName,
        *,
        dark: bool = True,
        connect: Callable[[], httpx.Client] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """``connect`` dials the live stream; without one the room is read once
        and not followed (the shots run that way)."""
        super().__init__()
        self.session = session
        self.connect = connect
        self.clock = clock or (lambda: datetime.now(UTC))
        self.start_dark = dark
        self.state = RoomState(room)
        self.trail = Trail.at(room)
        self.stop = threading.Event()
        #: Whether the live stream has been up for this room: a later "up" is
        #: a reconnection, and the room is read again to catch up.
        self.was_up = False
        #: Set once the room's first read is drawn, or its failure shown.
        self.ready = False
        #: Whether something may have moved the board since it was last read.
        self.board_moved = False

    # ── Setup

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return variables(DARK)

    def get_default_screen(self) -> RoomScreen:
        return RoomScreen()

    @property
    def window(self) -> RoomScreen:
        screen = self.screen_stack[0]
        assert isinstance(screen, RoomScreen)  # noqa: S101 - it's the default screen
        return screen

    @property
    def palette(self) -> Palette:
        return palette_of(dark=self.current_theme.dark)

    def on_mount(self) -> None:
        for theme in THEMES:
            self.register_theme(theme)
        self.theme = DARK_NAME if self.start_dark else LIGHT_NAME

    def on_ready(self) -> None:
        """The window is up: start reading the room."""
        self.window.composer.draft.focus()
        self.open_room(self.state.room)
        self.set_interval(TICK_S, self.tick)

    def on_unmount(self) -> None:
        self.stop.set()

    # ── The one way the state changes

    def dispatch(self, event: ev.Event) -> None:
        self.state = reduce(self.state, event)
        if self.state.returned_draft is not None:
            self.window.composer.take(self.state.returned_draft)
            self.state = draft_taken(self.state)
        if isinstance(event, ev.Loaded | ev.LoadFailed) and event.room == self.state.room:
            self.ready = True
        self.redraw()

    def redraw(self) -> None:
        drawn = view.frame(
            self.state,
            self.trail,
            self.palette,
            self.session.handle,
            self.clock(),
            following=self.connect is not None,
        )
        self.window.draw(
            drawn.rows,
            drawn.look,
            drawn.here,
            note=drawn.note,
            problem=drawn.problem,
            peek=None if drawn.peek is None else ("Board", drawn.peek),
        )

    def tick(self) -> None:
        if self.board_moved:
            self.board_moved = False
            self.reread_board()
        if self.state.working:
            self.redraw()

    def reread_board(self) -> None:
        """The board if it's open; closed, only what waits on you, for the count."""
        if self.trail.peek is Peek.BOARD:
            self.load_board(self.state.room)
        else:
            self.load_waiting(self.state.room)

    # ── Rooms and threads

    def open_room(self, room: RoomName) -> None:
        self.stop.set()
        self.stop = threading.Event()
        self.state = RoomState(room)
        self.trail = Trail.at(room, peek=self.trail.peek)
        self.was_up, self.ready, self.board_moved = False, False, False
        self.redraw()
        if self.connect is not None:
            self.follow(room, self.stop)
        self.load(room)
        if self.trail.peek is Peek.BOARD:
            self.load_board(room)

    def go_to_thread(self, episode: Episode) -> None:
        self.trail = self.trail.to(ThreadRoute(self.state.room, episode))
        if episode not in self.state.threads_read:
            self.load_thread(self.state.room, episode)
        self.redraw()
        self.window.composer.draft.focus()

    # ── Workers: each hands its events back to the app's thread

    @work(thread=True, group="load")
    def load(self, room: RoomName) -> None:
        self.call_from_thread(self.dispatch, self.session.load(room))

    @work(thread=True, group="thread")
    def load_thread(self, room: RoomName, episode: Episode) -> None:
        event = self.session.thread(room, episode)
        self.call_from_thread(self.dispatch, event)

    @work(thread=True, exclusive=True, group="board")
    def load_board(self, room: RoomName) -> None:
        self.call_from_thread(self.dispatch, self.session.board(room))

    @work(thread=True, exclusive=True, group="waiting")
    def load_waiting(self, room: RoomName) -> None:
        event = self.session.waiting(room)
        if event is not None:
            self.call_from_thread(self.dispatch, event)

    @work(thread=True, group="send")
    def send(self, room: RoomName, text: str, episode: Episode | None) -> None:
        self.call_from_thread(self.dispatch, self.session.send(room, text, episode))

    @work(thread=True, group="feed")
    def follow(self, room: RoomName, stop: threading.Event) -> None:
        assert self.connect is not None  # noqa: S101 - only started with one
        for event in feed.follow(self.connect, room, self.clock, stop):
            self.call_from_thread(self.heard, room, event)

    @work(thread=True, exclusive=True, group="rooms")
    def pick_room(self) -> None:
        listed = self.session.rooms()
        self.call_from_thread(
            self.push_screen, RoomsScreen(listed, self.state.room), self.switch_to
        )

    def heard(self, room: RoomName, event: ev.Event) -> None:
        """An event off the live stream: dropped if it's for a room left behind."""
        if room != self.state.room:
            return
        if isinstance(event, ev.FeedChanged) and event.up:
            if self.was_up:
                self.load(room)
            self.was_up = True
        self.dispatch(event)
        if moves_board(event):
            self.board_moved = True

    def switch_to(self, room: RoomName | None) -> None:
        if room is not None and room != self.state.room:
            self.open_room(room)

    # ── Intents from the widgets

    @on(intents.OpenThread)
    def opened_thread(self, intent: intents.OpenThread) -> None:
        self.go_to_thread(intent.episode)

    @on(intents.Send)
    def sent(self, intent: intents.Send) -> None:
        route = self.trail.here
        episode = route.episode if isinstance(route, ThreadRoute) else None
        self.window.composer.clear()
        self.send(self.state.room, intent.text, episode)

    @on(intents.FocusDraft)
    def to_draft(self, intent: intents.FocusDraft) -> None:
        draft = self.window.composer.draft
        draft.focus()
        if intent.typed:
            draft.insert(intent.typed)

    @on(intents.FocusTimeline)
    def to_timeline(self) -> None:
        timeline = self.window.timeline
        timeline.focus()
        timeline.action_move(-1)

    @on(intents.ClosePeek)
    def close_peek(self) -> None:
        self.trail = self.trail.closed()
        self.redraw()
        self.window.composer.draft.focus()

    @on(intents.ShowKeys)
    def show_keys(self) -> None:
        self.action_keys()

    # ── Keys (keymap.KEYS)

    def action_leave_thread(self) -> None:
        self.trail = self.trail.back()
        self.redraw()
        self.window.composer.draft.focus()

    def action_leader(self) -> None:
        self.push_screen(LeaderScreen(self.palette), self.lead_to)

    async def lead_to(self, action: str | None) -> None:
        if action is not None:
            await self.run_action(action)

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

    def action_open_all(self) -> None:
        self.window.timeline.open_all()

    def action_rooms(self) -> None:
        self.pick_room()

    def action_toggle_theme(self) -> None:
        self.theme = LIGHT_NAME if self.current_theme.dark else DARK_NAME
        self.redraw()

    def action_keys(self) -> None:
        self.push_screen(KeysScreen(self.palette))


def moves_board(event: ev.Event) -> bool:
    """Whether ``event`` may have moved the board: a row was written, a task
    was filed, taken or finished (a notice), or a thread moved (a ping)."""
    if isinstance(event, ev.BoardMoved):
        return True
    return isinstance(event, ev.Arrived) and isinstance(event.entry, Notice | Ping)
