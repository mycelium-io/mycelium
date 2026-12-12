# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The question before an act that can't be taken back: what it is, what
happens, and two buttons. It hands back :class:`~...state.asking.Yes` only
when the act's button was pressed, saying whether the question's box, if it
has one, was ticked; otherwise None.

Cancel has the focus when it opens, so no single key does the act: it takes
a move to the act's button (←, → or tab) and then enter. Escape cancels. The
box is reached with tab and ticked with space or enter, and ticking it does
nothing until the act's button is pressed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Checkbox, Static

from mycelium.tui.state.asking import Yes

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.state.asking import Asking


class Box(Checkbox):
    """A box ticked with a check, not Textual's ``X``, which reads as "no"."""

    BUTTON_INNER = "✓"


class ConfirmScreen(ModalScreen[Yes | None]):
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
            if self.asked.also is not None:
                yield Box(self.asked.also, value=True, id="also", compact=True)
            with Horizontal():
                yield Button("Cancel", id="cancel", compact=True)
                yield Button(
                    self.asked.does,
                    id="do",
                    classes="" if self.asked.danger else "-starts",
                    variant="error" if self.asked.danger else "primary",
                    compact=True,
                )

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def action_other(self) -> None:
        """The other button: there are only two."""
        cancel = self.query_one("#cancel", Button)
        (self.query_one("#do", Button) if cancel.has_focus else cancel).focus()

    @on(Button.Pressed)
    def pressed(self, event: Button.Pressed) -> None:
        if event.button.id != "do":
            self.dismiss(None)
            return
        boxes = self.query("#also").results(Checkbox)
        self.dismiss(Yes(also=any(box.value for box in boxes)))

    def action_cancel(self) -> None:
        self.dismiss(None)
