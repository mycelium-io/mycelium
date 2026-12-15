# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Enter on a message: what it points at, then what can be done with it
(:mod:`...state.message_menu`), on a short menu at the foot of the chat so
the message stays in view. Moving onto a target lights its words in the
message (``light``); enter does the chosen line, and each action's letter
does it from anywhere in the menu. It hands back the chosen line's id, or
None for esc."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.style import Style
from rich.text import Text
from textual import events, on
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from mycelium.tui.render.pieces import Labelled

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.message_menu import Action, Target


def target_id(i: int) -> str:
    return f"target:{i}"


def act_id(action: Action) -> str:
    return f"act:{action.act}"


class MessageScreen(ModalScreen[str | None]):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("escape", "cancel", show=False),
        Binding("tab", "move(1)", show=False),
        Binding("shift+tab", "move(-1)", show=False),
    ]

    def __init__(  # noqa: PLR0913 - what the menu is made of
        self,
        title: str,
        targets: Sequence[Target],
        actions: Sequence[Action],
        palette: Palette,
        light: Callable[[str | None], None],
    ) -> None:
        super().__init__()
        self.title_line, self.targets, self.actions = title, targets, actions
        self.palette, self.light = palette, light

    def compose(self) -> ComposeResult:
        p = self.palette
        with Vertical():
            yield Static(Text(self.title_line, Style(color=p.dim)), id="about")
            yield OptionList(*self._options())

    def on_mount(self) -> None:
        self.query_one(OptionList).highlighted = 0

    def _options(self) -> list[Option | None]:
        p = self.palette
        lines: list[Option | None] = [
            Option(
                # Underlined, as somewhere to go; the highlight's own colour
                # stays readable on it.
                Labelled(Text(t.label, Style(underline=True)), Text(t.detail, Style(color=p.dim))),
                id=target_id(i),
            )
            for i, t in enumerate(self.targets)
        ]
        if lines:
            # A rule between where it points and what can be done.
            lines.append(None)
        lines += [
            Option(Labelled(Text(a.label), Text(a.key, Style(color=p.dim))), id=act_id(a))
            for a in self.actions
        ]
        return lines

    @on(OptionList.OptionHighlighted)
    def lit(self, event: OptionList.OptionHighlighted) -> None:
        chosen = event.option.id or ""
        if chosen.startswith("target:"):
            self.light(self.targets[int(chosen.removeprefix("target:"))].lit)
        else:
            self.light(None)

    @on(OptionList.OptionSelected)
    def picked(self, event: OptionList.OptionSelected) -> None:
        self.dismiss(event.option.id)

    def on_key(self, event: events.Key) -> None:
        for action in self.actions:
            if event.key == action.key:
                event.stop()
                self.dismiss(act_id(action))
                return

    def action_move(self, step: int) -> None:
        options = self.query_one(OptionList)
        if step > 0:
            options.action_cursor_down()
        else:
            options.action_cursor_up()

    def action_cancel(self) -> None:
        self.dismiss(None)
