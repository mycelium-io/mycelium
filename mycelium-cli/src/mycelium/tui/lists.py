# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The schedules and links peeks: two lists the hub keeps for the room.

:class:`Lists` is the app's layer over :class:`~.members.Members`. The
schedules (``ctrl+x c``) are read when the peek opens and each tick while
it's open, since a run moves them with no frame on the feed. The links
(``ctrl+x l``) come from message search and are read when the peek opens.

Choosing a schedule offers its menu, as the app's row menu does: run it now,
pause or resume it, renew it, delete it (which asks first), mention its agent
or open its task. Choosing a link offers to open it in the browser, copy it,
or show where it was said.
"""

from __future__ import annotations

import webbrowser

from textual import on, work

from mycelium.tui.members import Members
from mycelium.tui.state.links import Reference, WebLink
from mycelium.tui.state.model import RoomName
from mycelium.tui.state.navigation import Peek
from mycelium.tui.state.pick import Choice
from mycelium.tui.state.schedules import ACT_LABELS, Schedule, ScheduleAct, acts, asking
from mycelium.tui.ui import intents
from mycelium.tui.ui.screens.confirm import ConfirmScreen


class Lists(Members):
    # ── Opening

    def action_schedules(self) -> None:
        self._toggle(Peek.SCHEDULES)

    def action_links(self) -> None:
        self._toggle(Peek.LINKS)

    def _toggle(self, peek: Peek) -> None:
        self.trail = self.trail.toggle(peek)
        self.redraw()
        if self.trail.peek is peek:
            self._read(peek, self.state.room)
            self.window.peek.focus()
        else:
            self.window.composer.draft.focus()

    def peeks_tick(self) -> None:
        super().peeks_tick()
        if self.trail.peek is Peek.SCHEDULES:
            self.load_schedules(self.state.room)

    def peeks_opened(self, room: RoomName) -> None:
        super().peeks_opened(room)
        if self.trail.peek is not None:
            self._read(self.trail.peek, room)

    def _read(self, peek: Peek, room: RoomName) -> None:
        if peek is Peek.SCHEDULES:
            self.load_schedules(room)
        elif peek is Peek.LINKS:
            self.load_links(room)

    @work(thread=True, exclusive=True, group="schedules")
    def load_schedules(self, room: RoomName) -> None:
        self.call_from_thread(self.dispatch, self.session.schedules(room))

    @work(thread=True, exclusive=True, group="links")
    def load_links(self, room: RoomName) -> None:
        self.call_from_thread(self.dispatch, self.session.links(room))

    # ── A schedule

    @on(intents.ChooseSchedule)
    def chose_schedule(self, intent: intents.ChooseSchedule) -> None:
        schedule = next((s for s in self.state.schedules or () if s.name == intent.name), None)
        if schedule is None:
            return
        offered = [Choice(a.value, *ACT_LABELS[a]) for a in acts(schedule)]
        offered.append(Choice("mention", f"Mention @{schedule.owner}", "in the draft"))
        if schedule.task is not None:
            offered.append(Choice("task", "Open its task", str(schedule.task)))
        self._pick(schedule.name, offered, lambda chosen: self.do_for_schedule(schedule, chosen))

    def do_for_schedule(self, schedule: Schedule, chosen: str | None) -> None:
        if chosen == "mention":
            self.mention(schedule.owner)
        elif chosen == "task" and schedule.task is not None:
            self.read_page(schedule.task)
        elif chosen in {a.value for a in ScheduleAct}:
            act = ScheduleAct(chosen)
            asked = asking(act, schedule)
            room = self.state.room
            if asked is None:
                self.act_on_schedule(room, schedule.name, act)
                return

            def answered(yes: bool | None) -> None:
                if yes:
                    self.act_on_schedule(room, schedule.name, act)

            self.push_screen(ConfirmScreen(asked), answered)

    @work(thread=True, group="act")
    def act_on_schedule(self, room: RoomName, name: str, act: ScheduleAct) -> None:
        problem = self.session.schedule_act(room, name, act)
        if problem is not None:
            self.call_from_thread(self.dispatch, problem)
        self.call_from_thread(self.dispatch, self.session.schedules(room))

    # ── A link

    @on(intents.ChooseLink)
    def chose_link(self, intent: intents.ChooseLink) -> None:
        link = intent.link
        offered: list[Choice] = []
        if isinstance(link, WebLink):
            offered.append(Choice("open", "Open in the browser", link.host))
        offered.append(Choice("copy", "Copy it", "to the clipboard"))
        offered.append(Choice("show", "Show where it was said", f"@{link.said.by}"))
        self._pick(_text(link), offered, lambda chosen: self.do_for_link(link, chosen))

    def do_for_link(self, link: WebLink | Reference, chosen: str | None) -> None:
        if chosen == "open" and isinstance(link, WebLink):
            webbrowser.open(link.url)
        elif chosen == "copy":
            self.copy_to_clipboard(_text(link))
        elif chosen == "show":
            said = link.said
            if said.thread is not None:
                self.go_to_thread(said.thread)
            else:
                self.trail = self.trail.home()
                self.land_on(said.message)


def _text(link: WebLink | Reference) -> str:
    return link.url if isinstance(link, WebLink) else link.latest
