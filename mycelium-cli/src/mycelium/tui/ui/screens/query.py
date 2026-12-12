# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A screen that asks the hub as you type: once the typing rests, the query
is asked off the app's thread, and the answer is listed under the scope the
hub read in it. Enter hands back the chosen row.

Search everything (:mod:`.search`) and find in the room (:mod:`.find`) are
both one of these. Each says what it asks, how a row is drawn, and what the
answer says about itself; the waiting, the asking and the choosing are here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.style import Style
from rich.text import Text
from textual import events, on, work
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from mycelium.tui.state import events as ev

if TYPE_CHECKING:
    from collections.abc import Callable

    from rich.console import RenderableType
    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.timer import Timer

    from mycelium.tui.render.palette import Palette

#: How long typing rests before the hub is asked, as the app waits.
SETTLE_S = 0.2


class QueryScreen[A, R](ModalScreen[R | None]):
    """Asks with ``ask`` and lists the answer's rows; hands back the one chosen."""

    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "cancel", show=False)]
    #: What the input says before anything is typed.
    placeholder = ""
    #: Whether an empty query is asked too (search shows what's recent).
    asks_empty = True

    def __init__(self, ask: Callable[[str], A | ev.Problem], palette: Palette) -> None:
        super().__init__()
        self.ask_hub, self.palette = ask, palette
        self.rows: tuple[R, ...] = ()
        self.settling: Timer | None = None
        #: The query whose answer is drawn, None until one is.
        self.answered_for: str | None = None

    # ── What each screen says

    def rows_of(self, answer: A) -> tuple[R, ...]:
        raise NotImplementedError

    def scope_of(self, answer: A) -> tuple[str, ...]:
        """The clauses the hub read in the query, shown above the rows."""
        raise NotImplementedError

    def row(self, item: R) -> RenderableType:
        raise NotImplementedError

    def summary(self, answer: A, query: str) -> tuple[str, bool]:
        """What's said under the rows, and whether it's a problem."""
        if self.rows_of(answer):
            return "", False
        return ("Nothing found." if query.strip() else "Nothing here yet."), False

    def empty(self) -> str:
        """What's said before anything is asked, when an empty query isn't."""
        return ""

    def choose(self, item: R) -> None:
        self.dismiss(item)

    # ── Asking

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Input(placeholder=self.placeholder, id="filter")
            yield Static(id="scope")
            yield OptionList()
            yield Static(id="said")

    def on_mount(self) -> None:
        self.query_one("#scope", Static).display = False
        self.say("")
        self._ask_or_wait("")

    @on(Input.Changed)
    def typed(self, event: Input.Changed) -> None:
        if self.settling is not None:
            self.settling.stop()
        query = event.value
        self.settling = self.set_timer(SETTLE_S, lambda: self._ask_or_wait(query))

    def _ask_or_wait(self, query: str) -> None:
        if query.strip() or self.asks_empty:
            self.ask(query)
            return
        self.rows = ()
        self.query_one(OptionList).clear_options()
        self.query_one("#scope", Static).display = False
        self.answered_for = query
        self.say(self.empty())

    @work(thread=True, exclusive=True, group="query")
    def ask(self, query: str) -> None:
        self.app.call_from_thread(self.answered, query, self.ask_hub(query))

    def answered(self, query: str, answer: A | ev.Problem) -> None:
        if query != self.query_one(Input).value:
            return  # typed on since: its own answer is coming
        self.answered_for = query
        if isinstance(answer, ev.Problem):
            self.say(answer.reason, problem=True)
            return
        self.rows = self.rows_of(answer)
        scope = self.query_one("#scope", Static)
        clauses = self.scope_of(answer)
        scope.display = bool(clauses)
        scope.update(Text("  ".join(clauses), Style(color=self.palette.accent)))
        options = self.query_one(OptionList)
        options.clear_options()
        if self.rows:
            options.add_options([Option(self.row(r), id=str(i)) for i, r in enumerate(self.rows)])
            options.highlighted = 0
        said, problem = self.summary(answer, query)
        self.say(said, problem=problem)

    # ── Choosing

    @on(Input.Submitted)
    def pick_highlighted(self) -> None:
        options = self.query_one(OptionList)
        if options.highlighted is not None and self.rows:
            self.choose(self.rows[options.highlighted])

    @on(OptionList.OptionSelected)
    def picked(self, event: OptionList.OptionSelected) -> None:
        self.choose(self.rows[event.option_index])

    def on_key(self, event: events.Key) -> None:
        # ↑ and ↓ move the list while the input keeps the typing.
        if event.key in ("up", "down"):
            event.stop()
            options = self.query_one(OptionList)
            if event.key == "up":
                options.action_cursor_up()
            else:
                options.action_cursor_down()

    def action_cancel(self) -> None:
        self.dismiss(None)

    def say(self, said: str, *, problem: bool = False) -> None:
        line = self.query_one("#said", Static)
        line.display = bool(said)
        colour = self.palette.red if problem else self.palette.faint
        line.update(Text(said, Style(color=colour)))
