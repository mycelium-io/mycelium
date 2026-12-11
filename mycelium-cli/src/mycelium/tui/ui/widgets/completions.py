# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What's being typed could be, listed above the draft: a member for ``@``, a
memory for ``[[``, a skill for ``/`` (:mod:`...state.completion`). It never
takes the focus: the draft keeps it, and while the list is open its keys move
through the list, pick and dismiss (:class:`.composer.Draft`)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual.widgets import OptionList
from textual.widgets.option_list import Option

if TYPE_CHECKING:
    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.completion.typing import Offer, Typing


class CompletionList(OptionList, can_focus=False):
    def __init__(self) -> None:
        super().__init__(id="completions")
        self.display = False
        #: What's being typed that the list is for, and what it offers.
        self.typing: Typing | None = None
        self.found: list[Offer] = []
        #: What esc closed the list on: it stays closed until what's being
        #: typed changes.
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
        same = [o.id for o in found] == [o.id for o in self.found]
        redraw = found != self.found
        lit = self.highlighted if same else 0
        self.typing, self.found = typing, found
        if redraw:
            # A group's count arriving changes its line, not what's listed:
            # the same row stays lit.
            self.clear_options()
            self.add_options(Option(_line(o, palette), id=o.id) for o in found)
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


#: The most a line takes: the list's widest (``styles.tcss``) less its padding.
LINE_MOST = 58


def _line(offer: Offer, palette: Palette) -> Text:
    """One line an offer, cut short to fit: a decision's title is its text."""
    line = Text(offer.label)
    if offer.detail:
        line.append(f"  {offer.detail}", Style(color=palette.dim))
    line.truncate(LINE_MOST, overflow="ellipsis")
    return line
