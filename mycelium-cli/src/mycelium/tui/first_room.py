# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room to open, picked on the room switcher (``ctrl+r``'s), when the TUI
starts with none: no ``--room``, and this terminal isn't in one.

It's a small app of its own, drawn as the TUI draws, that hands back the room
chosen; the TUI then opens it (``mycelium tui``). Escape picks nothing and the
TUI doesn't open. A hub with no rooms never gets here: there's nothing to
pick, and the plain line saying what to run is the right answer
(:mod:`.data.ready`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from textual.app import App
from textual.screen import Screen

from mycelium.tui import choices
from mycelium.tui.render.palette import of as palette_of
from mycelium.tui.state.model import RoomName
from mycelium.tui.ui.screens.pick import PickScreen
from mycelium.tui.ui.theme import DARK_NAME, LIGHT_NAME, THEMES, variables

if TYPE_CHECKING:
    from mycelium.tui.state.model import RoomListing

#: What the switcher asks, when it's the first thing the TUI shows.
ASKS = "Pick a room to open"


class FirstRoom(App[RoomName | None]):
    CSS_PATH = Path(__file__).parent / "ui" / "styles.tcss"

    def __init__(self, listed: list[RoomListing], *, dark: bool = True) -> None:
        super().__init__()
        self.listed, self.start_dark = listed, dark

    def get_theme_variable_defaults(self) -> dict[str, str]:
        return variables(palette_of(dark=True))

    def get_default_screen(self) -> Screen:
        return Screen()

    def on_mount(self) -> None:
        for theme in THEMES:
            self.register_theme(theme)
        self.theme = DARK_NAME if self.start_dark else LIGHT_NAME
        listed = choices.room_choices(self.listed, RoomName(""), datetime.now(UTC))
        palette = palette_of(dark=self.start_dark)
        self.push_screen(PickScreen(ASKS, listed, palette), self.chosen)

    def chosen(self, room: str | None) -> None:
        self.exit(RoomName(room) if room else None)
