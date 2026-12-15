# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The stream: everything that happens in a room, one line each, in time order.

The app's Stream tab (``lib/room-stream.ts``), from the entries the room
already holds: what was said in the channel and in every thread, the board's
notices, pull request changes and memory writes. Nothing is ranked or hidden.
The only condensing is :func:`fold`: the same kind of change, by the same
person, on the same task, in the same minute, is one line. :func:`lanes` gives
each thread a column, so conversations running at the same time can be told
apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from mycelium.tui.state.model import Entry, Episode, Handle, Notice, Said, Saved

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from mycelium.tui.state.model import MessageId

#: Saving a row in one of these is the board change itself, which its notice
#: already says, so the save isn't a line of its own.
BOARD_FOLDERS = ("work/", "decisions/", "status/", "failed/")


class Kind(StrEnum):
    MESSAGE = "message"
    BOARD = "board"
    #: A pull request changed (an ``upstream`` notice).
    GITHUB = "github"
    SAVED = "saved"


@dataclass(frozen=True)
class Event:
    entry: Said | Notice | Saved
    kind: Kind
    #: Who did it; None for the hub, or GitHub.
    who: Handle | None
    #: The task's thread it happened in, or None for the room's channel.
    episode: Episode | None

    @property
    def id(self) -> MessageId:
        return self.entry.id

    @property
    def at(self) -> datetime:
        return self.entry.at


@dataclass(frozen=True)
class Line:
    """One event, or several the same folded into it."""

    event: Event
    #: Events folded into it after the first, oldest first.
    more: tuple[Event, ...] = ()


def event_of(entry: Entry) -> Event | None:
    """The stream's event for ``entry``, or None when it isn't one: a ping
    (the message it's about is a line itself), a coordination frame, a floor
    change, or the save of a board row."""
    if isinstance(entry, Said):
        if not entry.text.strip():
            return None
        return Event(entry, Kind.MESSAGE, entry.sender, entry.episode)
    if isinstance(entry, Notice):
        if entry.subkind == "floor":
            return None
        if entry.subkind == "upstream":
            return Event(entry, Kind.GITHUB, None, entry.episode)
        return Event(entry, Kind.BOARD, entry.by, entry.episode)
    if isinstance(entry, Saved):
        if entry.key.startswith(BOARD_FOLDERS):
            return None
        return Event(entry, Kind.SAVED, entry.by, None)
    return None


def fold(events: Iterable[Event]) -> tuple[Line, ...]:
    """A change that follows one of the same kind, by the same person, on the
    same task, in the same minute, joins its line. Messages never fold: each
    is something someone said."""
    lines: list[Line] = []
    for event in events:
        above = lines[-1] if lines else None
        if (
            above is not None
            and event.kind is not Kind.MESSAGE
            and above.event.kind is event.kind
            and above.event.who == event.who
            and above.event.episode == event.episode
            and _minute(above.event.at) == _minute(event.at)
        ):
            lines[-1] = Line(above.event, (*above.more, event))
            continue
        lines.append(Line(event))
    return tuple(lines)


def stream(entries: Iterable[Entry], *, last: int | None = None) -> tuple[Line, ...]:
    """The room's stream, oldest first; only the ``last`` lines, if given."""
    lines = fold(e for e in map(event_of, entries) if e is not None)
    return lines[-last:] if last else lines


@dataclass(frozen=True)
class Lane:
    """A thread's lane: its column, its color, and the lines it spans."""

    episode: Episode
    column: int
    first: int
    last: int
    #: Which of the palette's lane colors.
    color: int


def lanes(lines: tuple[Line, ...], colors: int) -> tuple[Lane, ...]:
    """Each thread's lane, from its first line to its last, so a lane drawn
    down the gutter shows when that conversation started and stopped. A
    column is used again once its thread has ended, so the gutter is only as
    wide as the most threads running at once. A thread keeps its own color
    (:func:`color_of`) unless one running beside it has it already."""
    spans: dict[Episode, list[int]] = {}
    for at, line in enumerate(lines):
        episode = line.event.episode
        if episode is not None:
            spans.setdefault(episode, [at, at])[1] = at
    ends: list[int] = []
    laid: list[Lane] = []
    for episode, (first, last) in spans.items():
        column = next((c for c, end in enumerate(ends) if end < first), len(ends))
        if column == len(ends):
            ends.append(last)
        else:
            ends[column] = last
        taken = {lane.color for lane in laid if lane.last >= first}
        own = color_of(episode, colors)
        free = [c for c in range(colors) if c not in taken]
        color = own if own not in taken or not free else free[0]
        laid.append(Lane(episode, column, first, last, color))
    return tuple(laid)


def color_of(episode: Episode, colors: int) -> int:
    """A thread's own color, from its id, so it's the same every time."""
    h = 0
    for char in episode:
        h = (h * 31 + ord(char)) & 0xFFFFFFFF
    return h % colors


def _minute(at: datetime) -> datetime:
    return at.replace(second=0, microsecond=0)
