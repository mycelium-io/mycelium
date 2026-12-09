# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Search everything (``ctrl+f``), as the app's search does it: type, and once the
typing settles the hub is asked; one ranked list comes back, each row saying
what it is, under the scope the hub read in the query (``#checkout``,
``@ada``, ``memory:``). Enter hands back the chosen hit; what it opens is the
app's to say (:mod:`...pickers`).

A flow run (an episode) has no view in the TUI yet, so choosing one says it
opens in the app rather than closing the search.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar

from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual import events, on, work
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.timer import Timer
from textual.widgets import Input, OptionList, Static
from textual.widgets.option_list import Option

from mycelium.tui.state import events as ev
from mycelium.tui.state.search import LABELS, Found, Hit, HitKind

if TYPE_CHECKING:
    from collections.abc import Callable

    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.render.palette import Palette

#: How long typing rests before the hub is asked, as the app waits.
SETTLE_S = 0.2

#: What choosing a hit the TUI can't open says.
ELSEWHERE = {
    HitKind.EPISODE: "Flow runs open in the app: the TUI has no view of them yet.",
    HitKind.UNKNOWN: "This TUI doesn't know that kind of result yet.",
}


class SearchScreen(ModalScreen[Hit | None]):
    BINDINGS: ClassVar[list[BindingType]] = [Binding("escape", "cancel", show=False)]

    def __init__(self, search: Callable[[str], Found | ev.Problem], palette: Palette) -> None:
        super().__init__()
        self.search, self.palette = search, palette
        self.hits: tuple[Hit, ...] = ()
        self.settling: Timer | None = None
        #: The query whose answer is drawn, None until one is.
        self.answered_for: str | None = None

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Input(placeholder="Search memories, messages, rooms…", id="filter")
            yield Static(id="scope")
            yield OptionList()
            yield Static(id="said")

    def on_mount(self) -> None:
        self.query_one("#scope", Static).display = False
        self.say("")
        self.ask("")

    # ── Asking

    @on(Input.Changed)
    def typed(self, event: Input.Changed) -> None:
        if self.settling is not None:
            self.settling.stop()
        query = event.value
        self.settling = self.set_timer(SETTLE_S, lambda: self.ask(query))

    @work(thread=True, exclusive=True, group="search")
    def ask(self, query: str) -> None:
        self.app.call_from_thread(self.answered, query, self.search(query))

    def answered(self, query: str, answer: Found | ev.Problem) -> None:
        if query != self.query_one(Input).value:
            return  # typed on since: its own answer is coming
        self.answered_for = query
        if isinstance(answer, ev.Problem):
            self.say(answer.reason, problem=True)
            return
        self.hits = answer.hits
        scope = self.query_one("#scope", Static)
        scope.display = bool(answer.scope)
        scope.update(Text("  ".join(answer.scope), Style(color=self.palette.accent)))
        options = self.query_one(OptionList)
        options.clear_options()
        if answer.hits:
            options.add_options(
                [Option(self._row(h), id=str(i)) for i, h in enumerate(answer.hits)]
            )
            options.highlighted = 0
            self.say("")
        else:
            self.say("Nothing found." if query.strip() else "Nothing here yet.")

    # ── Choosing

    @on(Input.Submitted)
    def pick_highlighted(self) -> None:
        options = self.query_one(OptionList)
        if options.highlighted is not None and self.hits:
            self._choose(self.hits[options.highlighted])

    @on(OptionList.OptionSelected)
    def picked(self, event: OptionList.OptionSelected) -> None:
        self._choose(self.hits[event.option_index])

    def _choose(self, hit: Hit) -> None:
        if hit.kind in ELSEWHERE:
            self.say(ELSEWHERE[hit.kind])
            return
        self.dismiss(hit)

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

    # ── Drawing

    def say(self, said: str, *, problem: bool = False) -> None:
        line = self.query_one("#said", Static)
        line.display = bool(said)
        colour = self.palette.red if problem else self.palette.faint
        line.update(Text(said, Style(color=colour)))

    def _row(self, hit: Hit) -> Table:
        p = self.palette
        row = Table.grid(expand=True, padding=(0, 2), pad_edge=False)
        row.add_column(width=7, no_wrap=True)
        row.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        row.add_column(justify="right", no_wrap=True, max_width=32, overflow="ellipsis")
        row.add_row(
            # Dim, not faint: it's read on the highlighted row too.
            Text(LABELS[hit.kind], Style(color=p.dim)),
            Text(hit.title),
            Text(hit.subtitle, Style(color=p.dim)),
        )
        return row
