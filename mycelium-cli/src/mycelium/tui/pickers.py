# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The palette, and the pickers behind it.

``ctrl+p`` lists every command by name with its key, and runs the one
chosen. Some commands are pickers: choose one thing, it's acted on, and
you're back in the chat. A room is switched to, a task's thread opened, and a
file or a person put into the draft as a ``[[link]]`` or an ``@mention``
(the memory picker opens a page, so it lives with the peeks, :mod:`.peeks`).
``ctrl+f`` searches everything, and what it finds is opened the same ways.

A picker's list is read when it's asked for, in a worker, and the picker opens
once it's read; what a list says is :mod:`.choices`'. A read that fails says
so on the status line, and nothing opens.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual import work

from mycelium.tui import choices
from mycelium.tui.peeks import Peeks
from mycelium.tui.state import events as ev
from mycelium.tui.state import found
from mycelium.tui.state.model import Episode, Handle, MemoryKey, RoomName, Said
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.state.search import Hit, HitKind
from mycelium.tui.ui.screens.find import FindScreen
from mycelium.tui.ui.screens.pick import PickScreen
from mycelium.tui.ui.screens.search import SearchScreen

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from textual.screen import ScreenResultCallbackType

    from mycelium.tui.state.pick import Choice


class Pickers(Peeks):
    #: The app's clock, which a shot fixes (:class:`..app.MyceliumApp`).
    clock: Callable[[], datetime]

    # ── What the app provides

    def go_to_thread(self, episode: Episode) -> None:
        raise NotImplementedError

    def switch_to(self, room: str | None) -> None:
        raise NotImplementedError

    # ── The palette

    def action_palette(self) -> None:
        self._pick("Run a command", choices.commands(), self.run_command)

    async def run_command(self, action: str | None) -> None:
        if action is not None:
            await self.run_action(action)

    # ── Pickers

    def action_rooms(self) -> None:
        self.pick_room()

    def action_threads(self) -> None:
        self.pick_thread()

    def action_files(self) -> None:
        self.pick_file()

    def action_people(self) -> None:
        # Who's in the room is already known: nothing to read.
        listed = choices.people_choices(self.state.members, self.session.handle)
        self._pick("Mention someone", listed, self.mention)

    @work(thread=True, exclusive=True, group="pick")
    def pick_room(self) -> None:
        listed = self.session.rooms()
        if isinstance(listed, ev.Problem):
            self.call_from_thread(self.dispatch, listed)
            return
        found = choices.room_choices(listed, self.state.room, self.clock())
        self.call_from_thread(self._pick, "Switch room", found, self.switch_to)

    @work(thread=True, exclusive=True, group="pick")
    def pick_thread(self) -> None:
        read = self.session.board(self.state.room)
        # Read, it's the board's latest too.
        self.call_from_thread(self.dispatch, read)
        if isinstance(read, ev.BoardLoaded):
            found = choices.thread_choices(read.board)
            self.call_from_thread(self._pick, "Open a task's thread", found, self.open_thread)

    @work(thread=True, exclusive=True, group="pick")
    def pick_file(self) -> None:
        listed = self.session.files(self.state.room)
        if isinstance(listed, ev.Problem):
            self.call_from_thread(self.dispatch, listed)
            return
        found = choices.file_choices(listed)
        self.call_from_thread(self._pick, "Link a file", found, self.link_file)

    # ── Search everything

    def action_search(self) -> None:
        self.push_screen(SearchScreen(self.session.search, self.palette), self.go_to)

    def action_find(self) -> None:
        """Find in what's in front: the thread's messages in a thread, else the room's."""
        room = self.state.room
        here = self.trail.here
        thread = here.episode if isinstance(here, ThreadRoute) else None
        where = "this thread" if thread is not None else f"#{room}"
        screen = FindScreen(
            lambda query: self.session.find(room, query, thread),
            self.palette,
            where=where,
            now=self.clock,
            in_thread=thread is not None,
        )
        self.push_screen(screen, lambda said: self.open_found(room, said))

    def open_found(self, room: RoomName, said: found.Said | None) -> None:
        """A found message, opened: its thread, or the chat, with the cursor on it."""
        if said is None:
            return
        self.switch_to(room)
        if said.thread is not None:
            self.go_to_thread(said.thread)
        else:
            self.trail = self.trail.home()
        self.land_on(said.message)

    def go_to(self, hit: Hit | None) -> None:
        """Open what a search found: a room, a memory's page, a message in its
        thread or in the chat; a member is @mentioned in the draft. One in
        another room switches to it first."""
        if hit is None:
            return
        match hit.kind:
            case HitKind.ROOM:
                self.switch_to(hit.room)
            case HitKind.MEMORY:
                self.switch_to(hit.room)
                self.read_page(MemoryKey(hit.id))
            case HitKind.MESSAGE:
                self.find_message(hit.room, hit.id)
            case HitKind.AGENT:
                self.mention(hit.id)
            case _:
                pass  # the search said these open elsewhere, and stayed open

    @work(thread=True, exclusive=True, group="pick")
    def find_message(self, room: RoomName, message_id: str) -> None:
        """Which thread a message is in, read, then the message there."""
        found = self.session.message(room, message_id)
        if found is None:
            found = ev.Problem("That message isn't there any more.")
        if isinstance(found, ev.Problem):
            self.call_from_thread(self.dispatch, found)
            return
        self.call_from_thread(self.show_message, room, found)

    def show_message(self, room: RoomName, said: Said) -> None:
        self.switch_to(room)
        if said.episode is not None:
            self.go_to_thread(said.episode)
        else:
            self.trail = self.trail.home()
        self.land_on(said.id)

    # ── What choosing does

    def open_thread(self, episode: str | None) -> None:
        if episode is not None:
            self.go_to_thread(Episode(episode))

    def link_file(self, key: str | None) -> None:
        if key is not None:
            self.into_draft(f"[[{MemoryKey(key)}]] ")

    def mention(self, handle: str | None) -> None:
        if handle is not None:
            self.into_draft(f"@{Handle(handle)} ")

    def _pick(
        self, placeholder: str, listed: list[Choice], then: ScreenResultCallbackType[str | None]
    ) -> None:
        self.push_screen(PickScreen(placeholder, listed, self.palette), then)
