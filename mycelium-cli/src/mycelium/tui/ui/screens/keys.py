# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every key, on ``?``, read off :data:`...keymap.KEYS`."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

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
        text = Text()
        text.append("Keys\n\n", style=f"bold {p.fg}")
        for keys, says in keymap.listed():
            text.append(f"{keys:<9}", style=f"bold {p.accent}")
            text.append(f"{says}\n", style=p.dim)
        text.append("\nesc closes this", style=p.faint)
        yield Static(text)

    def action_close(self) -> None:
        self.dismiss(None)
