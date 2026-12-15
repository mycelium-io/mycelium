# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every key, on ``?``, read off :data:`...keymap.KEYS`."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.console import Group
from rich.table import Table
from rich.text import Text
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import Static

from mycelium.tui import keymap
from mycelium.tui.render.palette import Palette

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType


class KeysScreen(ModalScreen[None]):
    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape,question_mark,q", "close", show=False)]

    def __init__(self, palette: Palette) -> None:
        super().__init__()
        self.palette = palette

    def compose(self) -> ComposeResult:
        p = self.palette
        groups = [self._group(heading, keys) for heading, keys in keymap.listed()]
        # Two columns: what works anywhere and after ctrl+x, then writing,
        # the chat and a peek.
        half = 2
        grid = Table.grid(padding=(0, 4))
        grid.add_column()
        grid.add_column()
        grid.add_row(Group(*groups[:half]), Group(*groups[half:]))
        yield Static(
            Group(
                Text("Keys\n", style=f"bold {p.fg}"),
                grid,
                Text("\nesc closes this", style=p.faint),
            )
        )

    def _group(self, heading: str, keys: list[tuple[str, str]]) -> Group:
        p = self.palette
        # Two columns, two spaces apart, so a long line about a key wraps
        # under itself rather than under the keys.
        rows = Table.grid(padding=(0, 2))
        rows.add_column(no_wrap=True)
        rows.add_column()
        for shown, says in keys:
            rows.add_row(Text(shown, style=f"bold {p.accent}"), Text(says, style=p.dim))
        return Group(Text(heading, style=f"bold {p.fg}"), rows, Text(""))

    def action_close(self) -> None:
        self.dismiss(None)
