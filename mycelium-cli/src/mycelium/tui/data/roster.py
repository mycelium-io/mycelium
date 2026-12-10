# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's roster from the hub's two reads: who the members are, and what
each is doing (:mod:`..state.agents`)."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from mycelium.tui.data.reads import unset
from mycelium.tui.state.agents import (
    Agent,
    Floor,
    Other,
    Person,
    Present,
    Roster,
    floors_by_handle,
)
from mycelium.tui.state.model import Episode, Handle

if TYPE_CHECKING:
    from mycelium_backend_client.models import (
        FloorEntryRead,
        PresentMemberRead,
        RoomAgentEntry,
        RoomMembers,
        RoomPresenceRead,
    )


def roster(members: RoomMembers, presence: RoomPresenceRead) -> Roster:
    subscriptions: dict[Handle, tuple[str, ...]] = {}
    for sub in presence.subscriptions:
        who = _handle(sub.handle)
        subscriptions[who] = (*subscriptions.get(who, ()), sub.describe)
    return Roster(
        people=tuple(Person(_handle(p.handle), p.via.value) for p in members.people),
        agents=(
            *(_agent(a, engine=False) for a in members.agents),
            *(_agent(a, engine=True) for a in members.engines),
        ),
        others=tuple(Other(_handle(o.handle), bool(unset(o.holds_task))) for o in members.others),
        present=MappingProxyType({_handle(m.handle): _present(m) for m in presence.members}),
        floors=floors_by_handle(tuple(_floor(f) for f in presence.floors)),
        paused=MappingProxyType({_handle(p.handle): _handle(p.by) for p in presence.paused}),
        subscriptions=MappingProxyType(subscriptions),
    )


def _agent(entry: RoomAgentEntry, *, engine: bool) -> Agent:
    owner = unset(entry.owner)
    # "unknown" is what an old manifest says for no owner.
    known = owner and owner.removeprefix("@").lower() != "unknown"
    return Agent(_handle(entry.handle), _handle(owner) if known else None, engine=engine)


def _present(member: PresentMemberRead) -> Present:
    return Present(
        handle=_handle(member.handle),
        kind=member.kind,
        status=unset(member.status),
        title=unset(member.title),
        can_reply=unset(member.can_reply),
        cant_reply_why=unset(member.cant_reply_why),
        wake_pending=bool(unset(member.wake_pending)),
    )


def _floor(entry: FloorEntryRead) -> Floor:
    return Floor(
        episode=Episode(entry.episode),
        holder=_handle(entry.holder),
        speakers=tuple(_handle(h) for h in entry.speakers),
        name=unset(entry.title) or entry.thread,
    )


def _handle(value: str) -> Handle:
    return Handle(value.removeprefix("@"))
