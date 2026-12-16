# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Find in the room or thread in front (``ctrl+x /``), as the app's find bar
reaches past what's loaded: its History, read from message search.

The query is the hub's grammar (``from:carol task:pin-strcase-utils lockfile``). In a
thread, every query carries ``thread:<episode>``, as the app's thread view
scopes it, so what's found is that thread's.
"""

from __future__ import annotations

from dataclasses import dataclass

from mycelium.tui.state.found import Said
from mycelium.tui.state.model import Episode


@dataclass(frozen=True)
class Matches:
    query: str
    #: How many messages match in all; more than are listed when it's large.
    total: int = 0
    #: Newest first.
    found: tuple[Said, ...] = ()
    #: The clauses the hub read in the query, as typed: ``from:carol``, ``-is:edited``.
    scope: tuple[str, ...] = ()
    #: What it couldn't read in the query, in the hub's words.
    problems: tuple[str, ...] = ()


def scoped(query: str, thread: Episode | None) -> str:
    """``query`` as it's asked: in a thread, only that thread's messages."""
    return f"thread:{thread} {query}".strip() if thread is not None else query.strip()
