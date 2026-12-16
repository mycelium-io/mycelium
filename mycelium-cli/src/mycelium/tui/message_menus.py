# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Enter on a message, and what its menu does (:mod:`.ui.screens.message`).

:class:`MessageMenus` is what :class:`~.app.MyceliumApp` is built on: it
opens the menu for a message, lights a target's words in the chat while it's
chosen, and carries out the chosen line. A web link opens in the browser and
a reference where this computer's ``[links]`` says, as the links panel opens
them; a memory opens beside the chat, a member's menu opens, and a thread
opens in place. An email address or a path is copied. A reply or a quote goes into the draft as the app adds it;
a thread or a task is made on the hub, then opened.

Enter on a status line, a notice or a line the room raised, opens the same
menu with what that line points at (:mod:`.state.notice_menu`).
"""

from __future__ import annotations

import webbrowser
from typing import TYPE_CHECKING

from textual import on, work

from mycelium.tui.page_blocks import PageBlocks
from mycelium.tui.render import labels
from mycelium.tui.state import events as ev
from mycelium.tui.state import message_actions as writes
from mycelium.tui.state.commands.plans import READ_ONLY
from mycelium.tui.state.links import href, is_web
from mycelium.tui.state.message_menu import Act, Points, actions, targets
from mycelium.tui.state.model import Episode, Handle, short_id
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.state.notice_menu import (
    notice_actions,
    notice_targets,
    raised_actions,
    raised_targets,
    saved_targets,
)
from mycelium.tui.state.timeline import NoticeRow, SavedRow
from mycelium.tui.ui import intents
from mycelium.tui.ui.screens.message import MessageScreen

if TYPE_CHECKING:
    from mycelium.tui.state.message_menu import Target
    from mycelium.tui.state.model import RoomName
    from mycelium.tui.state.timeline import MessageRow


class MessageMenus(PageBlocks):
    @on(intents.OpenMessageMenu)
    def open_message_menu(self, intent: intents.OpenMessageMenu) -> None:
        row = intent.row
        said = row.said
        in_channel = not isinstance(self.trail.here, ThreadRoute)
        threads = {
            short: (episode, name.title)
            for episode, name in self.state.names.items()
            if (short := short_id(episode))
        }
        found = targets(
            said.text,
            threads,
            memory_keys=self.state.memory_keys,
            addresses=self.addresses,
        )
        offered = actions(
            folded=intent.folded,
            thread=row.thread is not None,
            can_write=self.session.handle is not None,
            in_channel=in_channel,
        )
        timeline = self.window.timeline

        def light(lit: str | None) -> None:
            timeline.light(said.id, lit)

        def chosen(picked: str | None) -> None:
            light(None)
            timeline.focus()
            if picked is not None:
                self.do_for_message(row, found, picked, folded=intent.folded)

        first = said.text.strip().split("\n", 1)[0]
        self.push_screen(
            MessageScreen(f"@{said.sender} · {first}", found, offered, self.palette, light),
            chosen,
        )

    @on(intents.OpenStatusMenu)
    def open_status_menu(self, intent: intents.OpenStatusMenu) -> None:
        row = intent.row
        if isinstance(row, NoticeRow):
            notice = row.notice
            title = f"{labels.label(notice)} · {notice.title or notice.key}"
            found, offered = notice_targets(notice), notice_actions(notice)
            episode, link = notice.episode, notice.url
        elif isinstance(row, SavedRow):
            saved = row.saved
            title = saved.title or saved.key
            found, offered = saved_targets(saved), []
            episode, link = None, None
        else:
            raised = row.raised
            title = raised.text
            found, offered = raised_targets(raised), raised_actions(raised)
            episode, link = raised.episode, None
        if not found and not offered:
            self.dispatch(ev.Told("Nothing to open on that line."))
            return
        timeline = self.window.timeline

        def chosen(picked: str | None) -> None:
            timeline.focus()
            if picked is None:
                return
            if picked.startswith("target:"):
                self.go_to_target(found[int(picked.removeprefix("target:"))])
                return
            match Act(picked.removeprefix("act:")):
                case Act.THREAD if episode is not None:
                    self.go_to_thread(episode)
                case Act.COPY_LINK if link is not None:
                    self.copy_to_clipboard(link)
                    self.dispatch(ev.Told(f"Copied {link}."))
                case _:
                    pass

        # A status line has no words of its own to light as a target is chosen.
        self.push_screen(MessageScreen(title, found, offered, self.palette, lambda _: None), chosen)

    def do_for_message(  # noqa: C901, PLR0912 - one case per line of the menu
        self, row: MessageRow, found: list[Target], picked: str, *, folded: bool | None
    ) -> None:
        said = row.said
        if picked.startswith("target:"):
            self.go_to_target(found[int(picked.removeprefix("target:"))])
            return
        act = Act(picked.removeprefix("act:"))
        draft = self.window.composer.draft
        match act:
            case Act.UNFOLD | Act.FOLD:
                self.window.timeline.fold(said.id, open_=bool(folded))
            case Act.THREAD if row.thread is not None:
                self.go_to_thread(row.thread.episode)
            case Act.START_THREAD:
                self.message_to_thread(self.state.room, said.id)
            case Act.REPLY | Act.QUOTE:
                text = (
                    writes.reply_text(said.sender)
                    if act is Act.REPLY
                    else writes.quote_text(said.text, said.sender)
                )
                draft.text = writes.append_to_draft(draft.text, text)
                draft.move_cursor(draft.document.end)
                draft.focus()
            case Act.TASK:
                self.message_to_task(
                    self.state.room,
                    writes.task_title(said.text),
                    writes.task_body(said.text, said.sender),
                )
            case Act.COPY:
                self.copy_to_clipboard(said.text)
                self.dispatch(ev.Told("Copied the message."))
            case Act.COPY_SENDER:
                self.copy_to_clipboard(f"@{said.sender}")
                self.dispatch(ev.Told(f"Copied @{said.sender}."))

    def go_to_target(self, target: Target) -> None:
        """Go where ``target`` points."""
        match target.points:
            case Points.WEB if is_web(target.value):
                webbrowser.open(target.value)
            case Points.WEB:
                self.dispatch(ev.Problem("That link isn't http or https, so it doesn't open."))
            case Points.REF:
                opens = href(self.addresses_of(), target.value)
                if opens is None:
                    self.copy_to_clipboard(target.value)
                    scheme = target.value.split(":", 1)[0]
                    self.dispatch(
                        ev.Told(f"Copied {target.value}. Set [links] {scheme} to open it.")
                    )
                else:
                    webbrowser.open(opens)
            case Points.MEMORY:
                self.read_page(target.value)
            case Points.MEMBER:
                self.post_message(intents.ChooseMember(Handle(target.value)))
            case Points.THREAD:
                self.go_to_thread(Episode(target.value))
            case Points.EMAIL | Points.PATH:
                self.copy_to_clipboard(target.value)
                self.dispatch(ev.Told(f"Copied {target.value}."))

    @work(thread=True, group="command")
    def message_to_thread(self, room: RoomName, message: str) -> None:
        commands = self.commander()
        if commands is None:
            self.call_from_thread(self.dispatch, ev.Problem(READ_ONLY))
            return
        self.call_from_thread(self.made, room, commands.thread_from(room, message))

    @work(thread=True, group="command")
    def message_to_task(self, room: RoomName, title: str, body: str) -> None:
        commands = self.commander()
        if commands is None:
            self.call_from_thread(self.dispatch, ev.Problem(READ_ONLY))
            return
        self.call_from_thread(self.made, room, commands.task_from(room, title, body), title)

    def made(self, room: RoomName, result: Episode | None | ev.Problem, title: str = "") -> None:
        """Open what was made, if the room is still the one in front."""
        if isinstance(result, ev.Problem):
            self.dispatch(result)
        elif room == self.state.room and result is not None:
            self.go_to_thread(result)
        elif title:
            self.dispatch(ev.Told(f"Filed {title}."))
