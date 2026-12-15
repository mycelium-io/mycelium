# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a reader does with a block on a memory's page.

:class:`PageBlocks` is the app's layer over :class:`~.commanding.Commanding`.
Enter on a block offers its menu (:mod:`.state.blocks.acts`): unfold or fold
a diff, copy the command a frozen block ran or read its Details (and copy
one), tick or untick a check, file a
follow-up as a task or open the task it was filed as.

A tick and a filing are made at the version of the page the reader is
looking at (:mod:`.data.blocks.writes`), then the page is read again, so
what it shows is what the hub kept. Nothing here runs a block.
"""

from __future__ import annotations

from textual import on, work

from mycelium.tui.commanding import Commanding
from mycelium.tui.state import events as ev
from mycelium.tui.state.blocks.acts import BlockAct, Found, find, offers, title
from mycelium.tui.state.blocks.details import details
from mycelium.tui.state.blocks.interactive import FollowUp
from mycelium.tui.state.blocks.model import Block
from mycelium.tui.state.memory import Page
from mycelium.tui.state.model import MemoryKey, RoomName
from mycelium.tui.state.pick import Choice
from mycelium.tui.ui import intents


class PageBlocks(Commanding):
    @on(intents.ChooseBlock)
    def chose_block(self, intent: intents.ChooseBlock) -> None:
        key = self.trail.page
        page = self.state.pages.get(key) if key is not None else None
        if page is None:
            return
        found = find(page, intent.block)
        offered = offers(
            found,
            unfolded=intent.block in self.trail.unfolded,
            can_write=self.session.handle is not None,
        )
        if not offered:
            self.dispatch(ev.Told("Nothing to do with that block without a handle to act as."))
            return
        choices = [Choice(o.act.value, o.label, o.detail) for o in offered]
        self._pick(title(found), choices, lambda chosen: self.do_for_block(page, found, chosen))

    def do_for_block(self, page: Page, found: Found, chosen: str | None) -> None:
        if chosen is None:
            return
        room = self.state.room
        match BlockAct(chosen):
            case BlockAct.UNFOLD | BlockAct.FOLD:
                self.trail = self.trail.unfolding(found.key)
                self.redraw()
            case BlockAct.COPY_COMMAND if found.frozen is not None:
                self.copy_to_clipboard(found.frozen.command)
                self.dispatch(ev.Told("Copied the command."))
            case BlockAct.DETAILS if found.frozen is not None:
                self.show_details(found.frozen)
            case BlockAct.COPY_SOURCE:
                self.copy_to_clipboard(found.key)
                self.dispatch(ev.Told("Copied the block."))
            case BlockAct.TICK | BlockAct.UNTICK:
                ticked = BlockAct(chosen) is BlockAct.TICK
                self.tick_block(room, page.key, page.version, found.key, ticked=ticked)
            case BlockAct.FILE if isinstance(found.written, FollowUp):
                self.file_block(room, page.key, page.version, found.written)
            case BlockAct.OPEN_TASK if isinstance(found.written, FollowUp) and found.written.filed:
                self.read_page(found.written.filed.key)

    def show_details(self, block: Block) -> None:
        """The block's details, one to a row; enter on one copies it."""
        said = {d.name: d.value for d in details(block)}
        choices = [Choice(name, name, value) for name, value in said.items()]

        def copy(chosen: str | None) -> None:
            if chosen is not None:
                self.copy_to_clipboard(said[chosen])
                self.dispatch(ev.Told(f"Copied the {chosen.lower()}."))

        self._pick(f"Details of the {block.type}", choices, copy)

    @work(thread=True, group="act")
    def tick_block(  # noqa: PLR0913 - what a tick is
        self, room: RoomName, key: MemoryKey, read: int, source: str, *, ticked: bool
    ) -> None:
        commands = self.commander()
        if commands is None:
            return
        problem = commands.tick(room, key, read=read, source=source, ticked=ticked)
        if problem is not None:
            self.call_from_thread(self.dispatch, problem)
        self.call_from_thread(self.dispatch, self.session.page(room, key))

    @work(thread=True, group="act")
    def file_block(self, room: RoomName, key: MemoryKey, read: int, follow: FollowUp) -> None:
        commands = self.commander()
        if commands is None:
            return
        filed = commands.file_follow_up(room, key, read=read, follow_up=follow)
        if isinstance(filed, ev.Problem):
            self.call_from_thread(self.dispatch, filed)
        else:
            self.call_from_thread(self.dispatch, ev.Told(f"Filed {filed}."))
        self.call_from_thread(self.dispatch, self.session.page(room, key))
