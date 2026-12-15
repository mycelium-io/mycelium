# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Who's in a room, for the agents peek: the app's Members rail
(``agents-panel.tsx``) as values.

A :class:`Roster` is two hub reads put together: who the room's members are
(people, agents, engines and others, ``GET /rooms/{room}/members``) and what
each is doing now (presence, floors, pauses and subscriptions,
``GET /rooms/{room}/sessions/members``). :func:`groups` sorts the agents the
way the rail does, and :func:`standing` is the few words a row says.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from mycelium.tui.state.model import Episode, Handle


def _frozen() -> Mapping:
    return MappingProxyType({})


#: herdr's states for a pane, in the words a row uses (``blocked`` is an agent
#: stopped at a prompt, waiting on a person).
HERDR_SAYS = {"working": "working", "blocked": "waiting for input", "done": "done", "idle": "idle"}


@dataclass(frozen=True)
class Present:
    """A member the hub hears from: an ``await`` lease, or a herdr pane."""

    handle: Handle
    #: ``lease`` (polling ``await``) or ``herdr`` (a pane only).
    kind: str
    #: herdr's state for its pane, when it has one.
    status: str | None = None
    #: herdr's terminal title: what it's doing now.
    title: str | None = None
    #: False when the runner that keeps its token says it can't post.
    can_reply: bool | None = None
    cant_reply_why: str | None = None
    #: A mention waits for it, held until it goes idle.
    wake_pending: bool = False

    @property
    def herdr(self) -> bool:
        return self.kind == "herdr" or self.status in HERDR_SAYS


@dataclass(frozen=True)
class Floor:
    """A thread's floor: held by the flow running it, given to its speakers."""

    episode: Episode
    holder: Handle
    speakers: tuple[Handle, ...]
    #: The task the thread belongs to, else the thread's short id.
    name: str

    def says(self, handle: Handle) -> str:
        verb = "has the floor" if handle in self.speakers else "holds the floor"
        return f"{verb} · {self.name}"


@dataclass(frozen=True)
class Agent:
    handle: Handle
    owner: Handle | None = None
    #: An engine the hub runs (the conductor, a persona…), not a session.
    engine: bool = False


@dataclass(frozen=True)
class Machine:
    """One of the person's own machines, running an agent: its runner's id,
    and the name it goes by. Another person's machine is never one of these,
    so it's never named (:mod:`..data.machines`)."""

    id: str
    name: str


@dataclass(frozen=True)
class Person:
    handle: Handle
    #: How they came to be in the room: made it, were added, posted.
    via: str


@dataclass(frozen=True)
class Other:
    """A handle that holds a task or is present, but isn't a member here."""

    handle: Handle
    holds_task: bool = False


@dataclass(frozen=True)
class Roster:
    people: tuple[Person, ...] = ()
    agents: tuple[Agent, ...] = ()
    others: tuple[Other, ...] = ()
    present: Mapping[Handle, Present] = field(default_factory=_frozen)
    floors: Mapping[Handle, Floor] = field(default_factory=_frozen)
    #: Who paused each paused agent.
    paused: Mapping[Handle, Handle] = field(default_factory=_frozen)
    #: What each member asked to be woken for, in the hub's words.
    subscriptions: Mapping[Handle, tuple[str, ...]] = field(default_factory=_frozen)
    #: The agents one of the person's own machines started, and which one.
    machines: Mapping[Handle, Machine] = field(default_factory=_frozen)

    @property
    def members(self) -> int:
        return len(self.people) + len(self.agents)

    def machine_of(self, handle: Handle) -> Machine | None:
        """The person's machine running ``handle``, if one of theirs is."""
        return next((m for h, m in self.machines.items() if same(h, handle)), None)


def same(a: Handle | None, b: Handle | None) -> bool:
    """Whether two handles name the same member: the hub and the app match
    them without regard to case, so an owner written ``@Avery`` is ``avery``."""
    return a is not None and b is not None and a.lower() == b.lower()


def floors_by_handle(floors: tuple[Floor, ...]) -> Mapping[Handle, Floor]:
    """Each handle's floor: the one it holds, or was given a turn on."""
    out: dict[Handle, Floor] = {}
    for floor in floors:
        out[floor.holder] = floor
        for speaker in floor.speakers:
            out[speaker] = floor
    return MappingProxyType(out)


@dataclass(frozen=True)
class Groups:
    """The agents as the rail lists them: running sessions first, then the
    engines the hub runs, then the ones not running."""

    active: tuple[Agent, ...] = ()
    engines: tuple[Agent, ...] = ()
    idle: tuple[Agent, ...] = ()


def groups(roster: Roster) -> Groups:
    active = tuple(a for a in roster.agents if not a.engine and a.handle in roster.present)
    engines = tuple(a for a in roster.agents if a.engine)
    idle = tuple(a for a in roster.agents if not a.engine and a.handle not in roster.present)
    return Groups(active, engines, idle)


def standing(agent: Agent, roster: Roster) -> str | None:
    """What an agent's row says it's doing, most pressing first: whose turn
    it is, then whether it can reply, then its pane's state or its wait."""
    floor = roster.floors.get(agent.handle)
    if floor is not None:
        return floor.says(agent.handle)
    if agent.engine:
        return "engine"
    present = roster.present.get(agent.handle)
    if present is None:
        return None
    if present.can_reply is False:
        return "can't reply"
    if present.herdr:
        return HERDR_SAYS.get(present.status or "", present.status or "alive")
    return "awaiting" if present.kind == "lease" else None
