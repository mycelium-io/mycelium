# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""One room as the TUI knows it, and the one function that changes it.

:func:`reduce` takes a :class:`RoomState` and an event and returns the next
state; nothing else writes one. The history read, the live stream and the
person's own sends all go through it, so an entry is ordered and deduped in
one place, by the hub's id.
"""

from __future__ import annotations

import bisect
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType

from mycelium.tui.state import events as ev
from mycelium.tui.state.agents import Roster
from mycelium.tui.state.board import Board, Waiting
from mycelium.tui.state.links import Links
from mycelium.tui.state.memory import Page
from mycelium.tui.state.model import (
    Activity,
    Entry,
    Episode,
    Handle,
    Member,
    MemoryKey,
    MessageId,
    MessageThread,
    Reaction,
    Replies,
    RoomName,
    RoomSettings,
    Said,
    ThreadName,
)
from mycelium.tui.state.schedules import Schedule


class Status(StrEnum):
    LOADING = "loading"
    READY = "ready"
    FAILED = "failed"


def _frozen[K, V](items: Mapping[K, V] | None = None) -> Mapping[K, V]:
    return MappingProxyType(dict(items or {}))


@dataclass(frozen=True)
class RoomState:
    room: RoomName
    status: Status = Status.LOADING
    #: Why it failed to load, or why the last send didn't go.
    problem: str | None = None
    #: What the last command did, until the next is sent or something fails.
    told: str | None = None
    #: Everything read or heard, room and threads alike, oldest first.
    entries: tuple[Entry, ...] = ()
    #: Threads whose whole history has been read (opened at least once).
    threads_read: frozenset[Episode] = frozenset()
    members: Mapping[Handle, Member] = field(default_factory=_frozen)
    names: Mapping[Episode, ThreadName] = field(default_factory=_frozen)
    message_threads: Mapping[Episode, MessageThread] = field(default_factory=_frozen)
    settings: RoomSettings = field(default_factory=RoomSettings)
    working: Mapping[Handle, Activity] = field(default_factory=_frozen)
    feed_up: bool = False
    #: The board; None until it's been read, which is only while it's open.
    board: Board | None = None
    #: Who's in the room and what each is doing; None until the agents peek
    #: reads it, which is only while it's open.
    roster: Roster | None = None
    #: The room's schedules and links; None until their peeks read them.
    schedules: tuple[Schedule, ...] | None = None
    links: Links | None = None
    #: Every memory's key: read with the room, and a key added as one is
    #: written. The hub says nothing when one is deleted, so its key stays
    #: until the room is read again.
    memory_keys: frozenset[MemoryKey] = frozenset()
    #: Memories read for the peek, by key; one is read again when it changes.
    pages: Mapping[MemoryKey, Page] = field(default_factory=_frozen)
    #: What waits on the person; None until read, or with no handle to ask for.
    waiting: tuple[Waiting, ...] | None = None
    #: A draft a failed send handed back, for the composer to take once.
    returned_draft: str | None = None

    def said(self, message: MessageId) -> Said | None:
        for entry in reversed(self.entries):
            if isinstance(entry, Said) and entry.id == message:
                return entry
        return None

    def thread_of(self, parent: MessageId) -> MessageThread | None:
        return next((t for t in self.message_threads.values() if t.parent == parent), None)

    def responding(self, now: datetime) -> list[Activity]:
        """Who is working right now: anyone not heard from within their time
        has stopped, whether or not their ``done`` arrived."""
        return sorted((a for a in self.working.values() if a.until > now), key=lambda a: a.since)

    def title(self, episode: Episode) -> str | None:
        name = self.names.get(episode)
        if name is not None:
            return name.title
        thread = self.message_threads.get(episode)
        return thread.title if thread else None


def reduce(state: RoomState, event: ev.Event) -> RoomState:  # noqa: PLR0911
    """The state after ``event``."""
    match event:
        case ev.Loaded():
            if event.room != state.room:
                return state
            return replace(
                state,
                status=Status.READY,
                problem=None,
                entries=_merge(state.entries, event.entries),
                members=_frozen({m.handle: m for m in event.members}),
                names=_frozen({n.episode: n for n in event.names}),
                message_threads=_frozen({t.episode: t for t in event.message_threads}),
                settings=event.settings,
                waiting=event.waiting,
                memory_keys=event.memory_keys,
            )
        case ev.BoardLoaded():
            if event.room != state.room:
                return state
            # None is "couldn't ask"; an empty tuple is "nothing waits on you".
            waiting = state.waiting if event.waiting is None else event.waiting
            return replace(state, board=event.board, waiting=waiting)
        case ev.SchedulesLoaded():
            return state if event.room != state.room else replace(state, schedules=event.schedules)
        case ev.LinksLoaded():
            return state if event.room != state.room else replace(state, links=event.links)
        case ev.RosterLoaded():
            return state if event.room != state.room else replace(state, roster=event.roster)
        case ev.WaitingLoaded():
            return state if event.room != state.room else replace(state, waiting=event.waiting)
        case ev.SettingsLoaded():
            return state if event.room != state.room else replace(state, settings=event.settings)
        case ev.LoadFailed():
            if event.room != state.room:
                return state
            return replace(state, status=Status.FAILED, problem=event.reason)
        case ev.ThreadLoaded():
            return replace(
                state,
                entries=_merge(state.entries, event.said),
                threads_read=state.threads_read | {event.episode},
            )
        case ev.Arrived():
            return _arrive(state, event.entry)
        case ev.Reacted():
            return _react(state, event)
        case ev.Amended():
            return _amend(state, event)
        case ev.Working():
            return replace(
                state, working=_frozen({**state.working, event.activity.handle: event.activity})
            )
        case ev.Done():
            return replace(state, working=_without(state.working, event.handle))
        case ev.FeedChanged():
            return replace(state, feed_up=event.up)
        case ev.MemoryChanged(key=key) if key is not None and key not in state.memory_keys:
            return replace(state, memory_keys=state.memory_keys | {key})
        case ev.PageLoaded():
            if event.room != state.room:
                return state
            return replace(state, pages=_frozen({**state.pages, event.page.key: event.page}))
        case ev.Problem():
            return replace(state, problem=event.reason, told=None)
        case ev.Told():
            return replace(state, told=event.said, problem=None)
        case ev.SendFailed():
            return replace(
                state, problem=f"Not sent: {event.reason}", returned_draft=event.draft, told=None
            )
    return state


def draft_taken(state: RoomState) -> RoomState:
    """The state once the composer has taken back a returned draft."""
    return replace(state, returned_draft=None)


def _arrive(state: RoomState, entry: Entry) -> RoomState:
    if any(e.id == entry.id for e in state.entries):
        return state
    nxt = replace(state, entries=_merge(state.entries, (entry,)))
    if isinstance(entry, Said):
        # Whoever just said something has stopped working on it.
        nxt = replace(nxt, working=_without(nxt.working, entry.sender), problem=None)
        if entry.episode is not None and entry.episode in nxt.message_threads:
            nxt = replace(nxt, message_threads=_replied(nxt.message_threads, entry))
    return nxt


def _react(state: RoomState, event: ev.Reacted) -> RoomState:
    def on(said: Said) -> bool:
        return (event.message is not None and said.id == event.message) or (
            event.wire_id is not None and said.wire_id == event.wire_id
        )

    return _map_said(state, on, lambda s: replace(s, reactions=_with_reaction(s, event)))


def _amend(state: RoomState, event: ev.Amended) -> RoomState:
    # A message read from history knows only its read id; one that arrived live
    # knows its wire id too. The amendment names both, so either folds.
    def on(said: Said) -> bool:
        return said.sender == event.by and (
            event.target in (said.id, said.wire_id)
            or (event.read_target is not None and said.id == event.read_target)
        )

    return _map_said(state, on, lambda s: replace(s, text=event.text, edited=True))


def _map_said(
    state: RoomState, match: Callable[[Said], bool], change: Callable[[Said], Said]
) -> RoomState:
    entries = tuple(change(e) if isinstance(e, Said) and match(e) else e for e in state.entries)
    return state if entries == state.entries else replace(state, entries=entries)


def _with_reaction(said: Said, event: ev.Reacted) -> tuple[Reaction, ...]:
    """``said``'s reactions with the change: a new emoji goes last, and one
    nobody has on any more goes (``withReaction`` in ``lib/room-events.ts``)."""
    found = next((r for r in said.reactions if r.emoji == event.emoji), None)
    if event.on:
        if found is None:
            return (*said.reactions, Reaction(event.emoji, (event.by,)))
        if event.by in found.by:
            return said.reactions
        return tuple(
            Reaction(r.emoji, (*r.by, event.by)) if r is found else r for r in said.reactions
        )
    if found is None or event.by not in found.by:
        return said.reactions
    out = (
        Reaction(r.emoji, tuple(h for h in r.by if h != event.by)) if r is found else r
        for r in said.reactions
    )
    return tuple(r for r in out if r.by)


def _replied(
    threads: Mapping[Episode, MessageThread], said: Said
) -> Mapping[Episode, MessageThread]:
    assert said.episode is not None  # noqa: S101 - checked by the caller
    thread = threads[said.episode]
    was = thread.replies
    repliers = was.repliers if said.sender in was.repliers else (*was.repliers, said.sender)
    first_line = next((line.strip() for line in said.text.splitlines() if line.strip()), None)
    replies = Replies(was.count + 1, first_line, said.at, repliers)
    return _frozen({**threads, said.episode: replace(thread, replies=replies)})


def _merge(entries: tuple[Entry, ...], new: Iterable[Entry]) -> tuple[Entry, ...]:
    """``entries`` with ``new`` placed by time, each id once (the first kept)."""
    seen = {e.id for e in entries}
    out = list(entries)
    keys = [(e.at, e.id) for e in out]
    for entry in new:
        if entry.id in seen:
            continue
        seen.add(entry.id)
        at = bisect.bisect_right(keys, (entry.at, entry.id))
        keys.insert(at, (entry.at, entry.id))
        out.insert(at, entry)
    return tuple(out)


def _without[K, V](mapping: Mapping[K, V], key: K) -> Mapping[K, V]:
    if key not in mapping:
        return mapping
    return _frozen({k: v for k, v in mapping.items() if k != key})
