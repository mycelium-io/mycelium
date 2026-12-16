# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Find in the room or the thread in front (``ctrl+x /``): the app's find bar's
History, which searches past what's loaded (:mod:`...state.find`).

Each row is when a message was said, who said it, where, and the hub's window
of its text. Enter hands back the message; the app opens its thread or puts
the chat's cursor on it (:mod:`...pickers`). The asking is
:class:`.query.QueryScreen`'s.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.table import Table
from rich.text import Text

from mycelium.tui.render.when import ago
from mycelium.tui.state.find import Matches
from mycelium.tui.state.found import Said
from mycelium.tui.ui.screens.query import QueryScreen

if TYPE_CHECKING:
    from collections.abc import Callable
    from datetime import datetime

    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state import events as ev

#: What's said before anything's typed: what the query can say.
HINT = "Words to find, or from:carol, task:tokens, has:link, after:2d"


class FindScreen(QueryScreen[Matches, Said]):
    asks_empty = False

    def __init__(
        self,
        ask: Callable[[str], Matches | ev.Problem],
        palette: Palette,
        *,
        where: str,
        now: Callable[[], datetime],
        in_thread: bool = False,
    ) -> None:
        super().__init__(ask, palette)
        self.placeholder = f"Find in {where}…"
        self.now = now
        #: Found in one thread, a row needn't say which thread it's in.
        self.in_thread = in_thread

    def rows_of(self, answer: Matches) -> tuple[Said, ...]:
        return answer.found

    def scope_of(self, answer: Matches) -> tuple[str, ...]:
        # A thread's own clause is the screen's, not the person's: left out.
        return tuple(c for c in answer.scope if not c.startswith("thread:"))

    def empty(self) -> str:
        return HINT

    def summary(self, answer: Matches, query: str) -> tuple[str, bool]:  # noqa: ARG002 - said from the answer alone
        if answer.problems:
            return "  ".join(answer.problems), True
        shown, total = len(answer.found), answer.total
        if not shown:
            return "Nothing found.", False
        if total > shown:
            return f"The newest {shown} of {total}. Add a word or a field to narrow it.", False
        return f"{total} {'message' if total == 1 else 'messages'}", False

    def row(self, item: Said) -> Table:
        p = self.palette
        row = Table.grid(expand=True, padding=(0, 1), pad_edge=False)
        row.add_column(width=4, no_wrap=True, justify="right")
        row.add_column(no_wrap=True, max_width=16, overflow="ellipsis")
        row.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        cells = [
            Text(ago(item.at, self.now()), Style(color=p.dim)),
            Text(f"@{item.by}", Style(color=p.accent2)),
            Text(item.snippet or " ".join(item.text.split())),
        ]
        if not self.in_thread:
            row.add_column(justify="right", no_wrap=True, max_width=24, overflow="ellipsis")
            where = item.task_title or ("in a thread" if item.thread else "")
            cells.append(Text(where, Style(color=p.dim)))
        row.add_row(*cells)
        return row
