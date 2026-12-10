# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The members a mention being typed could be, listed above the draft
(:mod:`...state.mentioning`). It never takes the focus: the draft keeps it,
and while the list is open its keys move through the list, pick and dismiss
(:class:`.composer.Draft`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual.widgets import OptionList
from textual.widgets.option_list import Option

if TYPE_CHECKING:
    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.mentioning import Offer, Typing


class MentionList(OptionList, can_focus=False):
    def __init__(self) -> None:
        super().__init__(id="mentions")
        self.display = False
        #: The mention the list is for, and what it offers.
        self.typing: Typing | None = None
        self.found: list[Offer] = []
        #: A mention esc closed the list on: it stays closed until the
        #: mention being typed changes.
        self.dismissed: Typing | None = None

    @property
    def open(self) -> bool:
        return self.display and bool(self.found)

    def offer(self, typing: Typing | None, found: list[Offer], palette: Palette) -> None:
        """List ``found`` for ``typing``; close with nothing to offer."""
        if typing != self.dismissed:
            self.dismissed = None
        if typing is None or not found or typing == self.dismissed:
            self.close()
            return
        same = [o.handle for o in found] == [o.handle for o in self.found]
        redraw = found != self.found
        lit = self.highlighted if same else 0
        self.typing, self.found = typing, found
        if redraw:
            # A group's count arriving changes its line, not who's listed: the
            # same row stays lit.
            self.clear_options()
            self.add_options(Option(_line(o, palette), id=o.handle) for o in found)
            self.highlighted = lit
        self.display = True

    def move(self, step: int) -> None:
        if self.found:
            self.highlighted = ((self.highlighted or 0) + step) % len(self.found)

    def picked(self) -> Offer | None:
        """The offer lit, which a pick puts in the draft."""
        if not self.open:
            return None
        return self.found[self.highlighted or 0]

    def dismiss(self) -> None:
        self.dismissed = self.typing
        self.close()

    def close(self) -> None:
        self.typing, self.found = None, []
        self.clear_options()
        self.display = False


def _line(offer: Offer, palette: Palette) -> Text:
    line = Text(f"@{offer.handle}")
    if offer.detail:
        line.append(f"  {offer.detail}", Style(color=palette.dim))
    return line
