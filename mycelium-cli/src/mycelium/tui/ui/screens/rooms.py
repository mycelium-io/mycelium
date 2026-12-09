# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Switch room: type to narrow the list, enter to go."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual import events, on
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList
from textual.widgets.option_list import Option

from mycelium.tui.state.model import RoomName

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.data.session import RoomListing


class RoomsScreen(ModalScreen[RoomName | None]):
    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "cancel", show=False)]

    def __init__(self, listed: list[RoomListing], current: RoomName) -> None:
        super().__init__()
        self.listed, self.current = listed, current

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Input(placeholder="Switch room", id="filter")
            yield OptionList(*self._options(""))

    def _options(self, query: str) -> list[Option]:
        want = query.lower().strip()
        return [
            Option(
                room.name
                + ("  · private" if room.private else "")
                + ("  · here" if room.name == self.current else ""),
                id=room.name,
            )
            for room in self.listed
            if want in room.name.lower()
        ]

    @on(Input.Changed)
    def narrow(self, event: Input.Changed) -> None:
        options = self.query_one(OptionList)
        options.clear_options()
        options.add_options(self._options(event.value))
        if options.option_count:
            options.highlighted = 0

    @on(Input.Submitted)
    def pick_highlighted(self) -> None:
        options = self.query_one(OptionList)
        if options.option_count:
            self._go(options.get_option_at_index(options.highlighted or 0).id)

    @on(OptionList.OptionSelected)
    def pick(self, event: OptionList.OptionSelected) -> None:
        self._go(event.option.id)

    def on_key(self, event: events.Key) -> None:
        # ↑ and ↓ move the list while the filter keeps the typing.
        if event.key in ("up", "down"):
            event.stop()
            options = self.query_one(OptionList)
            if event.key == "up":
                options.action_cursor_up()
            else:
                options.action_cursor_down()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def _go(self, name: str | None) -> None:
        self.dismiss(RoomName(name) if name else None)
