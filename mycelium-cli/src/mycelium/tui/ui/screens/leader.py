# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What ``ctrl+x`` waits for: the letter of a view.

A screen of its own, so the letter never reaches the draft. It lists the views
at the foot of the window, takes one key and hands back the app action that
key names in :data:`...keymap.KEYS`, or nothing for any other key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text
from textual.screen import ModalScreen
from textual.widgets import Static

from mycelium.tui import keymap

if TYPE_CHECKING:
    from textual import events
    from textual.app import ComposeResult

    from mycelium.tui.render.palette import Palette


class LeaderScreen(ModalScreen[str | None]):
    def __init__(self, palette: Palette) -> None:
        super().__init__()
        self.palette = palette

    def compose(self) -> ComposeResult:
        p = self.palette
        said = Text("ctrl+x", Style(color=p.accent, bold=True))
        for key in keymap.leading():
            said.append(f"   {key.keys} ", Style(color=p.fg, bold=True))
            said.append(key.says, Style(color=p.dim))
        said.append("   esc ", Style(color=p.fg, bold=True))
        said.append("never mind", Style(color=p.dim))
        yield Static(said)

    def on_key(self, event: events.Key) -> None:
        event.stop()
        chosen = next((k.action for k in keymap.leading() if event.key in k.keys.split(",")), None)
        self.dismiss(chosen)
