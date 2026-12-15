# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The app's part in running a ``/`` command sent from the composer
(:mod:`.state.commands`): what the line does is worked out first, a missing
argument or a refusal is said on the problem line with the draft left as it
was, and the draft clears only once the hub has done it.

A schedule (which spends model turns again and again) is asked about first,
on a :class:`~.ui.screens.confirm.ConfirmScreen`; an agent isn't, since the
machine it starts on asks there. ``/memory <key>`` with nothing written opens
the person's editor on the page as it is, and saves only over that version:
if the page changed meanwhile, the save is refused and what they wrote goes
back in the draft. What went through is said quietly under the chat.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual import work

from mycelium.tui.data.commands import Commands
from mycelium.tui.lists import Lists
from mycelium.tui.state import draft
from mycelium.tui.state import events as ev
from mycelium.tui.state.commands import plans, signatures
from mycelium.tui.ui import editing
from mycelium.tui.ui.screens.confirm import ConfirmScreen

if TYPE_CHECKING:
    from mycelium.tui.state.asking import Yes
    from mycelium.tui.state.commands.plans import Plan, Ran, Refused, Runnable, Shown
    from mycelium.tui.state.model import RoomName


class Commanding(Lists):
    def __init__(self) -> None:
        super().__init__()
        #: Where commands are sent, made at the first one (:meth:`commander`).
        self.commands: Commands | None = None

    def commander(self) -> Commands | None:
        """The person's commands; None for a reader with no handle."""
        if self.commands is None and self.session.handle is not None:
            self.commands = Commands(
                self.session.client, self.session.handle, here=self.session.here
            )
        return self.commands

    def runs(self, text: str) -> bool:
        """Run ``text`` if it's a command; False for a message, to be sent."""
        if signatures.parse(text.strip()) is None:
            return False
        self.dispatch(ev.Told(None))
        self.prepare(self.state.room, text, self.window.composer.versions())
        return True

    @work(thread=True, group="command")
    def prepare(self, room: RoomName, text: str, versions: dict[str, int] | None) -> None:
        """Work out what ``text`` does, reading the person's machines first
        for ``/agent``. A memory is written over the version ``/``'s list
        showed (``versions``), or, before the list is read, the one there
        now; ``/memory <key>`` reads the page for the editor."""
        machines = None
        commands = self.commander()
        if plans.needs_machines(text) and commands is not None:
            read = commands.machines()
            if isinstance(read, ev.Problem):
                self.call_from_thread(self.dispatch, read)
                return
            machines = read
        planned = plans.plan(text, self.session.handle, machines)
        if planned is None:
            return
        if commands is not None and isinstance(planned, plans.EditMemory):
            shown = commands.shown(room, planned.key)
            if isinstance(shown, ev.Problem):
                self.call_from_thread(self.dispatch, shown)
            else:
                self.call_from_thread(self.editing, room, text, planned.key, shown)
            return
        if commands is not None and isinstance(planned, plans.WriteMemory) and versions is None:
            now = commands.version(room, planned.key)
            if isinstance(now, ev.Problem):
                self.call_from_thread(self.dispatch, now)
                return
            versions = {} if now is None else {planned.key: now}
        self.call_from_thread(self.planned, room, text, plans.seen(planned, versions))

    def editing(self, room: RoomName, text: str, key: str, shown: Shown) -> None:
        """The person's editor, on the page as it is; what they leave is
        saved over the version they saw."""
        if room != self.state.room:
            return
        written = editing.edit(self, shown.text)
        if written is None:
            self.dispatch(ev.Problem(draft.NO_EDITOR))
            return
        result = plans.edited(key, shown, written)
        if isinstance(result, plans.Ran):
            self.ran(room, text, result)
            return
        # Refused, it goes back in the draft, so nothing written is lost.
        self.carry(room, text, result, kept=f"/memory {key} {written}")

    def planned(self, room: RoomName, text: str, planned: Plan | Refused) -> None:
        if room != self.state.room:
            return
        if isinstance(planned, plans.Refused):
            self.dispatch(ev.Problem(planned.said))
            return
        if isinstance(planned, plans.EditMemory):
            self.dispatch(ev.Problem(plans.READ_ONLY))
            return
        asked = plans.asking(planned)
        if asked is None:
            self.carry(room, text, planned)
            return

        def answered(yes: Yes | None) -> None:
            if yes is not None:
                self.carry(room, text, planned)

        self.push_screen(ConfirmScreen(asked), answered)

    @work(thread=True, group="command")
    def carry(self, room: RoomName, text: str, plan: Runnable, kept: str | None = None) -> None:
        """Send ``plan``; ``kept`` is what the draft becomes if it's refused."""
        commands = self.commander()
        if commands is None:
            self.call_from_thread(self.dispatch, ev.Problem(plans.READ_ONLY))
            return
        self.call_from_thread(self.ran, room, text, commands.run(room, plan), kept)

    def ran(
        self, room: RoomName, text: str, result: Ran | ev.Problem, kept: str | None = None
    ) -> None:
        composer = self.window.composer
        if isinstance(result, ev.Problem):
            if kept is not None and composer.draft.text == text:
                composer.draft.text = kept
                result = ev.Problem(f"{result.reason} What you wrote is in the draft.")
            self.dispatch(result)
            return
        # What's been written since stays.
        if composer.draft.text == text:
            composer.clear()
        if room != self.state.room:
            return
        self.dispatch(ev.Told(result.said))
        if result.opens is not None:
            self.read_page(result.opens)
