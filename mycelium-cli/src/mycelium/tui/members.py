# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The agents peek: who's in the room, what each is doing, and an agent's
terminal.

:class:`Members` is the app's layer over :class:`~.pickers.Pickers`. The
roster is read when the peek opens and again each tick while it's open, since
presence comes with no frame on the feed. Choosing someone offers what can be
done with them: mention them, open an agent's profile, or watch its terminal
when it runs on this machine.

A terminal is read here through the :class:`Panes` the app was handed, every
:data:`WATCH_S` while it's watched, and goes nowhere but this window
(:mod:`.data.panes`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from textual import on, work

from mycelium.tui.data.panes import Local, Screen
from mycelium.tui.pickers import Pickers
from mycelium.tui.state.model import Handle, MemoryKey, RoomName
from mycelium.tui.state.navigation import Peek
from mycelium.tui.state.pick import Choice
from mycelium.tui.ui import intents

if TYPE_CHECKING:
    from textual.timer import Timer

#: How often a watched terminal is read again.
WATCH_S = 2.0


class Panes(Protocol):
    """Where agents' terminals are read: :class:`~.data.panes.Local`, or a
    stand-in."""

    def here(self, room: str, handle: str) -> bool: ...

    def screen(self, room: str, handle: str) -> Screen: ...


class Members(Pickers):
    def __init__(self) -> None:
        super().__init__()
        self.panes: Panes = Local()
        #: The watched terminal as last read; None until it's read.
        self.screen_shown: Screen | None = None
        self.terminal_timer: Timer | None = None

    # ── Opening

    def action_agents(self) -> None:
        self.trail = self.trail.toggle(Peek.AGENTS)
        self.redraw()
        if self.trail.peek is Peek.AGENTS:
            self.load_roster(self.state.room)
            self.window.peek.focus()
        else:
            self.window.composer.draft.focus()

    def peeks_tick(self) -> None:
        super().peeks_tick()
        if self.trail.peek is Peek.AGENTS and self.trail.watching is None:
            self.load_roster(self.state.room)

    def peeks_opened(self, room: RoomName) -> None:
        super().peeks_opened(room)
        if self.trail.peek is Peek.AGENTS:
            self.load_roster(room)

    @work(thread=True, exclusive=True, group="roster")
    def load_roster(self, room: RoomName) -> None:
        self.call_from_thread(self.dispatch, self.session.roster(room))

    # ── Choosing someone

    @on(intents.ChooseMember)
    def chose_member(self, intent: intents.ChooseMember) -> None:
        handle = intent.handle
        offered = [Choice("mention", f"Mention @{handle}", "in the draft")]
        roster = self.state.roster
        if roster is not None and any(a.handle == handle for a in roster.agents):
            offered.append(Choice("profile", "Open its profile", f"agents/{handle}"))
            if self.panes.here(self.state.room, handle):
                offered.append(Choice("watch", "Watch its terminal", "on this machine"))
        self._pick(f"@{handle}", offered, lambda chosen: self.do_for(handle, chosen))

    def do_for(self, handle: Handle, chosen: str | None) -> None:
        if chosen == "mention":
            self.mention(handle)
        elif chosen == "profile":
            self.read_page(MemoryKey(f"agents/{handle}"))
        elif chosen == "watch":
            self.open_terminal(handle)

    # ── Watching a terminal

    def open_terminal(self, handle: Handle) -> None:
        self.trail = self.trail.watch(handle)
        self.screen_shown = None
        self.redraw()
        self.window.peek.focus()
        self.read_screen(self.state.room, handle)
        if self.terminal_timer is None:
            self.terminal_timer = self.set_interval(WATCH_S, self.terminal_tick)

    def terminal_tick(self) -> None:
        handle = self.trail.watching
        if handle is None:
            if self.terminal_timer is not None:
                self.terminal_timer.stop()
                self.terminal_timer = None
            return
        self.read_screen(self.state.room, handle)

    @work(thread=True, exclusive=True, group="screen")
    def read_screen(self, room: RoomName, handle: Handle) -> None:
        shown = self.panes.screen(room, handle)
        self.call_from_thread(self.screen_read, handle, shown)

    def screen_read(self, handle: Handle, shown: Screen) -> None:
        if self.trail.watching != handle:
            return
        self.screen_shown = shown
        self.redraw()
