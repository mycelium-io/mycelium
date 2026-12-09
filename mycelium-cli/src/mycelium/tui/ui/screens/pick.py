# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A picker: type to narrow a list, enter to choose. Every list the TUI asks
you to choose from (rooms, memories) is one of these, narrowed the same way
(:func:`...state.pick.narrow`); it hands back the chosen one's id, or None."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events, on
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList
from textual.widgets.option_list import Option

from mycelium.tui.state.pick import Choice, narrow

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.render.palette import Palette


class PickScreen(ModalScreen[str | None]):
    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "cancel", show=False)]

    def __init__(self, placeholder: str, choices: list[Choice], palette: Palette) -> None:
        super().__init__()
        self.placeholder, self.choices, self.palette = placeholder, choices, palette

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Input(placeholder=self.placeholder, id="filter")
            yield OptionList(*self._options(""))

    def _options(self, query: str) -> list[Option]:
        found = [Option(self._line(c), id=c.id) for c in narrow(self.choices, query)]
        if found:
            return found
        said = "Nothing matches." if self.choices else "Nothing here yet."
        return [Option(Text(said, Style(color=self.palette.faint)), disabled=True)]

    def _line(self, choice: Choice) -> Table:
        """One line a choice: its label cut short to fit, its detail kept."""
        line = Table.grid(expand=True, padding=(0, 2), pad_edge=False)
        line.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        line.add_column(justify="right", no_wrap=True)
        line.add_row(Text(choice.label), Text(choice.detail, Style(color=self.palette.dim)))
        return line

    @on(Input.Changed)
    def narrowed(self, event: Input.Changed) -> None:
        options = self.query_one(OptionList)
        options.clear_options()
        options.add_options(self._options(event.value))
        options.highlighted = 0 if self._any(options) else None

    @on(Input.Submitted)
    def pick_highlighted(self) -> None:
        options = self.query_one(OptionList)
        if self._any(options):
            self.dismiss(options.get_option_at_index(options.highlighted or 0).id)

    @staticmethod
    def _any(options: OptionList) -> bool:
        """Whether there's a choice to pick, not only a line saying there isn't."""
        return options.option_count > 0 and not options.get_option_at_index(0).disabled

    @on(OptionList.OptionSelected)
    def picked(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)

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
