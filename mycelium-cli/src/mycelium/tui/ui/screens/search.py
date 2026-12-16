# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Search everything (``ctrl+f``), as the app's search does it: type, and once the
typing settles the hub is asked; one ranked list comes back, each row saying
what it is, under the scope the hub read in the query (``#dependencies``,
``@carol``, ``memory:``). Enter hands back the chosen hit; what it opens is the
app's to say (:mod:`...pickers`). The asking is :class:`.query.QueryScreen`'s.

A flow run (an episode) has no view in the TUI yet, so choosing one says it
opens in the app rather than closing the search.
"""

from __future__ import annotations

from rich.style import Style
from rich.table import Table
from rich.text import Text

from mycelium.tui.state.search import LABELS, Found, Hit, HitKind
from mycelium.tui.ui.screens.query import QueryScreen

#: What choosing a hit the TUI can't open says.
ELSEWHERE = {
    HitKind.EPISODE: "Flow runs open in the app: the TUI has no view of them yet.",
    HitKind.UNKNOWN: "This TUI doesn't know that kind of result yet.",
}


class SearchScreen(QueryScreen[Found, Hit]):
    placeholder = "Search memories, messages, rooms…"

    @property
    def hits(self) -> tuple[Hit, ...]:
        return self.rows

    def rows_of(self, answer: Found) -> tuple[Hit, ...]:
        return answer.hits

    def scope_of(self, answer: Found) -> tuple[str, ...]:
        return answer.scope

    def choose(self, item: Hit) -> None:
        if item.kind in ELSEWHERE:
            self.say(ELSEWHERE[item.kind])
            return
        self.dismiss(item)

    def row(self, item: Hit) -> Table:
        p = self.palette
        row = Table.grid(expand=True, padding=(0, 2), pad_edge=False)
        row.add_column(width=7, no_wrap=True)
        row.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        row.add_column(justify="right", no_wrap=True, max_width=32, overflow="ellipsis")
        row.add_row(
            # Dim, not faint: it's read on the highlighted row too.
            Text(LABELS[item.kind], Style(color=p.dim)),
            Text(item.title),
            Text(item.subtitle, Style(color=p.dim)),
        )
        return row
