# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The question before an act that can't be taken back: what it is, what
happens, and two buttons. It hands back True only when the act's button was
pressed.

Cancel has the focus when it opens, so no single key does the act: it takes
a move to the act's button (←, → or tab) and then enter. Escape cancels.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.state.controls import Asking


class ConfirmScreen(ModalScreen[bool]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", show=False),
        Binding("left,right", "other", show=False),
    ]

    def __init__(self, asked: Asking) -> None:
        super().__init__()
        self.asked = asked

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(self.asked.title, id="title", markup=False)
            yield Static(self.asked.says, id="says", markup=False)
            with Horizontal():
                yield Button("Cancel", id="cancel", compact=True)
                yield Button(self.asked.does, id="do", variant="error", compact=True)

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def action_other(self) -> None:
        """The other button: there are only two."""
        cancel = self.query_one("#cancel", Button)
        (self.query_one("#do", Button) if cancel.has_focus else cancel).focus()

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "do")

    def action_cancel(self) -> None:
        self.dismiss(False)
