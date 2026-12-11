# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Who is working, as the line over the composer says it (the app's
``RespondingLine``, ``lib/activity.ts``'s ``splitActivity``): those working
where you are on one row, and each other thread's on a row of its own that
names it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from mycelium.tui.state.model import Activity, Episode, Handle


@dataclass(frozen=True)
class Elsewhere:
    """Those working in another thread, or in the room while you're in a
    thread (``episode`` None)."""

    episode: Episode | None
    #: What the thread is called, or the room's name.
    title: str
    handles: tuple[Handle, ...]


@dataclass(frozen=True)
class Working:
    #: Those working where you are.
    here: tuple[Handle, ...] = ()
    elsewhere: tuple[Elsewhere, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.here or self.elsewhere)


def working(
    activities: Sequence[Activity],
    at: Episode | None,
    title: Callable[[Episode | None], str],
) -> Working:
    """``activities`` split by where they are: in ``at`` (None for the room's
    chat), or elsewhere, grouped by thread in the order they started."""
    here: list[Handle] = []
    groups: dict[Episode | None, list[Handle]] = {}
    for a in activities:
        if a.episode == at:
            here.append(a.handle)
        else:
            groups.setdefault(a.episode, []).append(a.handle)
    return Working(
        tuple(here),
        tuple(Elsewhere(e, title(e), tuple(hs)) for e, hs in groups.items()),
    )


def names(handles: Sequence[Handle]) -> str:
    """``@a``, ``@a and @b``, ``@a, @b and 1 other``: two named at most, as
    the app's ``RespondingNames`` writes them."""
    named = [f"@{h}" for h in handles[:2]]
    more = len(handles) - len(named)
    if more:
        return f"{', '.join(named)} and {more} {'other' if more == 1 else 'others'}"
    return " and ".join(named)


def verb(handles: Sequence[Handle]) -> str:
    return "is" if len(handles) == 1 else "are"
