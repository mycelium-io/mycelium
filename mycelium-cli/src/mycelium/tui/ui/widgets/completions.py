# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What's being typed could be, listed above the draft: a member for ``@``, a
memory for ``[[``, a command or a skill for ``/`` (:mod:`...state.completion`),
a value for a command's argument (:mod:`...state.commands.offers`). It never
takes the focus: the draft keeps it, and while the list is open its keys move
through the list, pick and dismiss (:class:`.composer.Draft`).

A list can open with nothing lit: an optional argument not started yet, so
enter still sends what's there, and the arrows or tab pick from it.

The ``@`` list's foot names the keys that pick each form of mention
(:func:`mention_keys`); it's never lit or picked."""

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
        #: The lines under the offers, which nothing lights.
        self.foot: list[Text] = []

    @property
    def open(self) -> bool:
        return self.display and bool(self.found)

    def offer(
        self,
        typing: Typing | None,
        found: list[Offer],
        palette: Palette,
        *,
        lit: bool = True,
        foot: list[Text] | None = None,
    ) -> None:
        """List ``found`` for ``typing``, the first lit unless ``lit`` is
        False, with ``foot`` under them; close with nothing to offer."""
        foot = foot or []
        if typing != self.dismissed:
            self.dismissed = None
        if typing is None or not found or typing == self.dismissed:
            self.close()
            return
        same = [o.id for o in found] == [o.id for o in self.found] and typing == self.typing
        redraw = found != self.found or not same or foot != self.foot
        row = self.highlighted if same else (0 if lit else None)
        self.typing, self.found, self.foot = typing, found, foot
        if redraw:
            # A group's count arriving changes its line, not what's listed:
            # the same row stays lit.
            self.clear_options()
            self.add_options(Option(_line(o, palette), id=o.id) for o in found)
            self.add_options(Option(line, disabled=True) for line in foot)
            self.highlighted = row
        self.display = True
        shown = min(len(found), MOST_ROWS) + len(foot)
        self.styles.max_height = MOST_ROWS + len(foot)
        # Up from the composer's top, by the rows shown and the rule.
        self.styles.offset = (0, -(shown + 1))

    def move(self, step: int) -> None:
        """Light the next row, or the first (``step`` > 0) or last when none is."""
        if not self.found:
            return
        if self.highlighted is None:
            self.highlighted = 0 if step > 0 else len(self.found) - 1
        else:
            self.highlighted = (self.highlighted + step) % len(self.found)

    def picked(self) -> Offer | None:
        """The offer lit, which a pick puts in the draft; None when none is."""
        if not self.open or self.highlighted is None:
            return None
        return self.found[self.highlighted]

    def dismiss(self) -> None:
        self.dismissed = self.typing
        self.close()

    def close(self) -> None:
        self.typing, self.found, self.foot = None, [], []
        self.clear_options()
        self.display = False


#: The most offers the list shows at once, its foot aside: its ``max-height``
#: (``styles.tcss``).
MOST_ROWS = 10

#: The most a line takes: the list's widest (``styles.tcss``) less its padding.
LINE_MOST = 58


def _line(offer: Offer, palette: Palette) -> Text:
    """One line an offer, cut short to fit: a decision's title is its text."""
    line = Text(offer.label)
    if offer.detail:
        line.append(f"  {offer.detail}", Style(color=palette.dim))
    line.truncate(LINE_MOST, overflow="ellipsis")
    return line


def mention_keys(palette: Palette, *, told_apart: bool) -> list[Text]:
    """The ``@`` list's foot: which key picks which form, and, until this
    terminal has shown it sends shift+enter and ctrl+enter as themselves, what
    to type where it sends them as enter."""
    keys = Text()
    for i, (key, form) in enumerate(_FORM_KEYS):
        if i:
            keys.append("  ")
        keys.append(key, Style(color=palette.accent, bold=True))
        keys.append(f" {form}", Style(color=palette.dim))
    if told_apart:
        return [keys]
    return [keys, Text("sent as enter here? type @! or @~", Style(color=palette.faint))]


#: The keys the foot names, as the keys screen writes them (``keymap.KEYS``),
#: and the form each puts in.
_FORM_KEYS = (("enter", "@name"), ("shift+enter", "@!name"), ("ctrl+enter", "@~name"))
