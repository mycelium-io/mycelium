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

    def _group(self, heading: str, keys: list[tuple[str, str]]) -> Text:
        p = self.palette
        text = Text()
        text.append(f"{heading}\n", style=f"bold {p.fg}")
        # The widest key, and two spaces: no key runs into what it does.
        width = max((len(shown) for shown, _ in keys), default=0) + 2
        for shown, says in keys:
            text.append(shown.ljust(width), style=f"bold {p.accent}")
            text.append(f"{says}\n", style=p.dim)
        return text

    def action_close(self) -> None:
        self.dismiss(None)
