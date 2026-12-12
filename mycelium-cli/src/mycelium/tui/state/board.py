# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's board as the TUI holds it, and how it splits into sections.

The hub works the board out (``GET /rooms/{room}/board`` and ``/waiting``,
frozen under ``epic`` in ``contracts/board-vocabulary.json``); this keeps what
it said as values and splits it the way the app's board does
(``components/board/room-board.tsx``): what waits on you first, then what's
going on in the room (each epic with its parts, then the tasks someone is on),
then what's up next. A task waiting on you is listed there and not again.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from mycelium.tui.state.model import Episode, Handle, MemoryKey


class PartState(StrEnum):
    """Where a task stands, as the hub says (``part_states``). A value a newer
    hub adds is :attr:`UNKNOWN`, shown plainly rather than refused."""

    DONE = "done"
    BLOCKED = "blocked"
    WAITING = "waiting"
    WORKING = "working"
    OPEN = "open"
    UNKNOWN = "unknown"

    @classmethod
    def _missing_(cls, value: object) -> PartState:
        del value
        return cls.UNKNOWN


class WaitingKind(StrEnum):
    """Why something waits on the person (``waiting_kinds``)."""

    APPROVE = "approve"
    ASK = "ask"
    TURN = "turn"
    TASK = "task"
    #: A kind a newer hub adds: still something for the person, said plainly.
    UNKNOWN = "unknown"

    @classmethod
    def _missing_(cls, value: object) -> WaitingKind:
        del value
        return cls.UNKNOWN


@dataclass(frozen=True)
class Latest:
    """The newest thing a person or agent said in a task's thread."""

    sender: Handle
    text: str
    at: datetime | None = None


@dataclass(frozen=True)
class Part:
    """A task: one standing alone, or one step of an epic."""

    #: The task's row: a memory, so a page can be opened or linked by it.
    key: MemoryKey
    title: str
    state: PartState
    episode: Episode | None = None
    holder: Handle | None = None
    assignee: Handle | None = None
    #: The tasks it starts after, by key.
    waiting_on: tuple[str, ...] = ()
    blocked_by: str | None = None
    latest: Latest | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class Epic:
    """A task other tasks are part of, with its parts in the order they run."""

    part: Part
    done: int
    total: int
    lead: Handle | None = None
    #: Its parts, in no order of their own: :attr:`steps` orders them.
    path: tuple[Part, ...] = ()
    #: The order the parts run in, by key; parts in one step run side by side.
    steps: tuple[tuple[str, ...], ...] = ()

    def in_order(self) -> list[tuple[int, Part]]:
        """Each part with the number of the step it runs in, first step first."""
        parts: dict[str, Part] = {p.key: p for p in self.path}
        return [
            (n, parts[k]) for n, step in enumerate(self.steps, start=1) for k in step if k in parts
        ]


@dataclass(frozen=True)
class Waiting:
    """Something waiting on the person: an ask, their turn, a task of theirs."""

    kind: WaitingKind
    key: str | None = None
    title: str | None = None
    episode: Episode | None = None
    sender: Handle | None = None
    text: str | None = None
    #: For an approval: ``approve``, ``choose`` or ``question``.
    ask_kind: str | None = None


@dataclass(frozen=True)
class Board:
    """The epics and tasks, as ``GET /board`` says. What waits on the person
    is read on its own (``GET /waiting``), since the status line counts it
    while the board is closed."""

    epics: tuple[Epic, ...] = ()
    #: Open tasks that are part of no open epic.
    tasks: tuple[Part, ...] = ()

    def titles(self) -> dict[str, str]:
        """Every task the board names, key to title."""
        named = {}
        for epic in self.epics:
            named[epic.part.key] = epic.part.title
            named.update({p.key: p.title for p in epic.path})
        named.update({t.key: t.title for t in self.tasks})
        return named


@dataclass(frozen=True)
class Sections:
    """The board in the order it reads."""

    waiting: tuple[Waiting, ...]
    epics: tuple[Epic, ...]
    #: Standalone tasks someone is on, or that are stopped.
    running: tuple[Part, ...]
    #: Standalone tasks not started, or waiting on others.
    next: tuple[Part, ...]

    @property
    def empty(self) -> bool:
        return not (self.waiting or self.epics or self.running or self.next)


def sections(board: Board, waiting: tuple[Waiting, ...] = ()) -> Sections:
    """``board`` and what waits on the person, split as the app splits them
    (``splitTasks``)."""
    yours = {w.key for w in waiting if w.key}
    standalone = [t for t in board.tasks if t.key not in yours]
    return Sections(
        waiting=waiting,
        epics=board.epics,
        # A state this TUI doesn't know is shown with what's going on, not dropped.
        running=tuple(t for t in standalone if t.state in _RUNNING),
        next=tuple(t for t in standalone if t.state in (PartState.OPEN, PartState.WAITING)),
    )


#: The standalone tasks that sit with the epics, as going on in the room.
_RUNNING = (PartState.WORKING, PartState.BLOCKED, PartState.UNKNOWN)
