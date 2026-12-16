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

import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from textual import on, work

from mycelium.tui import keymap, view
from mycelium.tui.data import art, feed, reads
from mycelium.tui.message_menus import MessageMenus
from mycelium.tui.peeks import TITLES
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import Episode, RoomName
from mycelium.tui.state.navigation import Peek, ThreadRoute, Trail
from mycelium.tui.state.room import RoomState, draft_taken, reduce
from mycelium.tui.state.sweep import Opening, frames, glints, plays
from mycelium.tui.ui import intents
from mycelium.tui.ui.screens.keys import KeysScreen
from mycelium.tui.ui.screens.leader import LeaderScreen
from mycelium.tui.ui.screens.room import RoomScreen
from mycelium.tui.ui.screens.sweep import SweepScreen
from mycelium.tui.ui.theme import DARK_NAME, LIGHT_NAME, THEMES, variables

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    import httpx
    from textual.binding import BindingType

    from mycelium.tui.data.session import Session
    from mycelium.tui.members import Panes
    from mycelium.tui.state.model import Episode, MessageId

#: How often the window is drawn again with nothing new, so someone who
#: stopped working without a word drops off the line over the composer. It's
#: also as often as the board (or, closed, what waits on you) is read again
#: after something moved it, so a busy room costs one read per tick, not per
#: message.
TICK_S = 5.0


class MyceliumApp(MessageMenus):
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
        panes: Panes | None = None,
        addresses: Callable[[], Mapping[str, str]] | None = None,
        opening: Opening | None = None,
    ) -> None:
        """``connect`` dials the live stream; without one the room is read once
        and not followed (the shots run that way). ``opening`` plays the
        sweep over the "m" while a room is read, at the start and on each
        switch, where it can be seen as meant (:mod:`.state.sweep`)."""
        super().__init__()
        self.session = session
        if panes is not None:
            self.panes = panes
        if addresses is not None:
            self.addresses_of = addresses
        self.connect = connect
        self.clock = clock or (lambda: datetime.now(UTC))
        self.start_dark = dark
        self.opening = opening
        self.state = RoomState(room)
        self.trail = Trail.at(room)
        self.stop = threading.Event()
        #: Whether the live stream has been up for this room: a later "up" is
        #: a reconnection, and the room is read again to catch up.
        self.was_up = False
        #: Set once the room's first read is drawn, or its failure shown.
        self.ready = False
        #: A message the chat's cursor goes to once it's drawn (a search's).
        self.landing: MessageId | None = None

    # ── Setup

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return variables(DARK)

    def get_default_screen(self) -> RoomScreen:
        return RoomScreen()

    def on_mount(self) -> None:
        for theme in THEMES:
            self.register_theme(theme)
        self.theme = DARK_NAME if self.start_dark else LIGHT_NAME

    def on_ready(self) -> None:
        """The window is up: start reading the room."""
        self.window.composer.draft.focus()
        self.open_room(self.state.room)
        self.set_interval(TICK_S, self.tick)

    def play_opening(self) -> None:
        """The sweep, over the room until it's read, when the TUI starts and
        on each switch; a held one (a shot's) whatever the terminal."""
        if self.opening is None or isinstance(self.screen, SweepScreen):
            return
        glyph = art.m()
        held = self.opening.held
        if held is None and not plays(os.environ, (self.size.width, self.size.height), glyph):
            return
        self.push_screen(
            SweepScreen(frames(glyph), held=held, glints=glints(glyph), read=lambda: self.ready)
        )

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
            screen=self.screen_shown,
            addresses=self.addresses,
        )
        route = self.trail.here
        self.window.composer.know(
            self.state.room,
            self.state.members,
            self.session.handle,
            route.episode if isinstance(route, ThreadRoute) else None,
        )
        self.window.draw(
            drawn.rows,
            drawn.look,
            drawn.here,
            note=drawn.note,
            problem=drawn.problem,
            told=drawn.told,
            peek=None
            if drawn.peek is None or self.trail.peek is None
            else (
                TITLES[self.trail.peek],
                drawn.peek,
                # The stream's newest line is its last; so is a terminal's.
                self.trail.peek is Peek.STREAM or self.trail.watching is not None,
            ),
            working=drawn.working,
        )
        if self.landing is not None:
            self.call_after_refresh(self.land)

    def land_on(self, message: MessageId) -> None:
        """The chat's cursor on ``message``, now or once the room's read."""
        self.landing = message
        self.redraw()

    def land(self) -> None:
        if self.landing is None:
            return
        if self.window.timeline.land(self.landing):
            self.landing = None
        elif self.read_here():
            # Read, and not there: further back than the chat reads.
            self.landing = None
            self.dispatch(ev.Problem("That message is further back than the chat goes."))

    def read_here(self) -> bool:
        """Whether what's in front, the room's chat or a thread, has been read."""
        here = self.trail.here
        if isinstance(here, ThreadRoute):
            return here.episode in self.state.threads_read
        return self.ready

    def tick(self) -> None:
        self.peeks_tick()
        if self.state.working:
            self.redraw()

    # ── Rooms and threads

    def open_room(self, room: RoomName) -> None:
        self.stop.set()
        self.stop = threading.Event()
        self.state = RoomState(room)
        self.trail = Trail.at(room, peek=self.trail.peek)
        self.was_up, self.ready, self.landing = False, False, None
        self.redraw()
        if self.connect is not None:
            self.follow(room, self.stop)
        self.load(room)
        self.peeks_opened(room)
        self.play_opening()

    def go_to_thread(self, episode: Episode) -> None:
        self.trail = self.trail.to(ThreadRoute(self.state.room, episode))
        if episode not in self.state.threads_read:
            self.load_thread(self.state.room, episode)
        self.redraw()
        self.window.composer.draft.focus()

    # ── Workers: each hands its events back to the app's thread

    @work(thread=True, group="load")
    def load(self, room: RoomName) -> None:
        # The person's [links] are read with the room, so a scheme they set
        # since opens from the chat.
        local = self.addresses_of()
        self.call_from_thread(setattr, self, "addresses", local)
        self.call_from_thread(self.dispatch, self.session.load(room))

    @work(thread=True, exclusive=True, group="settings")
    def load_settings(self, room: RoomName) -> None:
        event = self.session.settings(room)
        if event is not None:
            self.call_from_thread(self.dispatch, event)

    @work(thread=True, group="thread")
    def load_thread(self, room: RoomName, episode: Episode) -> None:
        event = self.session.thread(room, episode)
        self.call_from_thread(self.dispatch, event)

    @work(thread=True, group="send")
    def send(self, room: RoomName, text: str, episode: Episode | None) -> None:
        self.call_from_thread(self.dispatch, self.session.send(room, text, episode))

    @work(thread=True, group="feed")
    def follow(self, room: RoomName, stop: threading.Event) -> None:
        assert self.connect is not None  # noqa: S101 - only started with one
        for event in feed.follow(self.connect, room, self.clock, stop):
            self.call_from_thread(self.heard, room, event)

    def heard(self, room: RoomName, event: ev.Event) -> None:
        """An event off the live stream: dropped if it's for a room left behind."""
        if room != self.state.room:
            return
        if isinstance(event, ev.FeedChanged) and event.up:
            if self.was_up:
                self.load(room)
            self.was_up = True
        self.dispatch(event)
        self.peeks_heard(event)
        # A room setting written: the chat follows it from now, as the app does.
        if isinstance(event, ev.MemoryChanged) and (event.key or "").startswith(
            reads.SETTINGS_PREFIX
        ):
            self.load_settings(room)

    def switch_to(self, room: str | None) -> None:
        if room is not None and room != self.state.room:
            self.open_room(RoomName(room))

    # ── Intents from the widgets

    @on(intents.OpenThread)
    def opened_thread(self, intent: intents.OpenThread) -> None:
        self.go_to_thread(intent.episode)

    @on(intents.Send)
    def sent(self, intent: intents.Send) -> None:
        # A command runs, and clears the draft only once it has.
        if self.runs(intent.text):
            return
        route = self.trail.here
        episode = route.episode if isinstance(route, ThreadRoute) else None
        self.window.composer.clear()
        self.dispatch(ev.Told(None))
        self.send(self.state.room, intent.text, episode)

    @on(intents.FocusDraft)
    def to_draft(self, intent: intents.FocusDraft) -> None:
        draft = self.window.composer.draft
        draft.focus()
        if intent.typed:
            draft.insert(intent.typed)

    @on(intents.CountReach)
    @work(thread=True, exclusive=True, group="reach")
    def count_reach(self, intent: intents.CountReach) -> None:
        episode = Episode(intent.episode) if intent.episode else None
        read = self.session.reach(self.state.room, episode)
        # Uncounted, the list still says where each group reaches: no problem
        # line over a label.
        if not isinstance(read, ev.Problem):
            self.call_from_thread(self.window.composer.reached, episode, read)

    @on(intents.ListMemories)
    @work(thread=True, exclusive=True, group="complete-memories")
    def list_memories(self) -> None:
        room = self.state.room
        read = self.session.memories(room)
        # Unread, the list just offers nothing yet: no problem line for it.
        if not isinstance(read, ev.Problem):
            self.call_from_thread(self.window.composer.listed_memories, room, read)

    @on(intents.ListSkills)
    @work(thread=True, exclusive=True, group="complete-skills")
    def list_skills(self) -> None:
        room = self.state.room
        read = self.session.skills(room)
        if not isinstance(read, ev.Problem):
            self.call_from_thread(self.window.composer.listed_skills, room, read)

    @on(intents.ListMachines)
    @work(thread=True, exclusive=True, group="complete-machines")
    def list_machines(self) -> None:
        commands = self.commander()
        read = commands.machines() if commands is not None else []
        if not isinstance(read, ev.Problem):
            self.call_from_thread(self.window.composer.listed_machines, read)

    @on(intents.Say)
    def say(self, intent: intents.Say) -> None:
        self.dispatch(ev.Problem(intent.said))

    @on(intents.GoBack)
    def go_back(self) -> None:
        if isinstance(self.trail.here, ThreadRoute):
            self.action_leave_thread()
        else:
            self.window.composer.draft.focus()

    @on(intents.FocusTimeline)
    def to_timeline(self) -> None:
        timeline = self.window.timeline
        timeline.focus()
        timeline.action_move(-1)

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

    def action_edit(self) -> None:
        draft = self.window.composer.draft
        draft.focus()
        draft.action_edit()

    def action_open_all(self) -> None:
        self.window.timeline.open_all()

    def action_toggle_theme(self) -> None:
        self.theme = LIGHT_NAME if self.current_theme.dark else DARK_NAME
        self.redraw()

    def action_keys(self) -> None:
        self.push_screen(KeysScreen(self.palette))
