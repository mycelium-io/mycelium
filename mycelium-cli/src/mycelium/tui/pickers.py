# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The palette, and the pickers behind it.

``ctrl+p`` lists every command by name with its key, and runs the one
chosen. Some commands are pickers: choose one thing, it's acted on, and
you're back in the chat. A room is switched to, a task's thread opened, and a
file or a person put into the draft as a ``[[link]]`` or an ``@mention``
(the memory picker opens a page, so it lives with the peeks, :mod:`.peeks`).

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
from mycelium.tui.state.model import Episode, Handle, MemoryKey
from mycelium.tui.ui.screens.pick import PickScreen

if TYPE_CHECKING:
    from textual.screen import ScreenResultCallbackType

    from mycelium.tui.state.pick import Choice


class Pickers(Peeks):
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
        found = choices.room_choices(listed, self.state.room)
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
