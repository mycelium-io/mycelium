# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The values the TUI holds: what a room is made of, as plain frozen data.

Everything the hub sends is turned into these once, at the edge
(:mod:`mycelium.tui.data`), and everything above reads only these. Ids
are the hub's strings, never rebuilt: a thread's episode is passed on as the
hub gave it (CLAUDE.md), which the ``NewType``\\ s only make visible.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, NewType

from mycelium.message_context import Context
from mycelium.tui.state.chat_events import kinds as chat_kinds

if TYPE_CHECKING:
    from collections.abc import Mapping

RoomName = NewType("RoomName", str)
#: A thread's id, ``urn:mycelium:episode:{room}:{id}``, as the hub gave it.
Episode = NewType("Episode", str)
MessageId = NewType("MessageId", str)
Handle = NewType("Handle", str)
#: A memory's key, ``decisions/token-storage``, as the hub gave it.
MemoryKey = NewType("MemoryKey", str)


def short_id(episode: str) -> str | None:
    """A thread's short id, the last part of its episode (``threadShortId``).
    It's only for showing and finding: never rebuild an episode from it."""
    tail = episode.rsplit(":", 1)[-1]
    return tail if tail and tail != "live" else None


class MemberKind(StrEnum):
    PERSON = "person"
    AGENT = "agent"
    ENGINE = "engine"
    OTHER = "other"


@dataclass(frozen=True)
class Member:
    handle: Handle
    kind: MemberKind
    #: The person an agent belongs to, when it says.
    owner: Handle | None = None


@dataclass(frozen=True)
class Reaction:
    emoji: str
    by: tuple[Handle, ...]


@dataclass(frozen=True)
class Said:
    """A message somebody wrote: in the room, or in one of its threads."""

    id: MessageId
    sender: Handle
    at: datetime
    #: Its markdown, with any context block taken out (``message_context``).
    text: str
    #: The thread it's in; None for the room itself.
    episode: Episode | None = None
    kind: str = "broadcast"
    context: Context | None = None
    reactions: tuple[Reaction, ...] = ()
    edited: bool = False
    #: A conductor post's structured line, said in a few words, when it has one.
    conductor: str | None = None
    #: Whether it's the line a conductor run opens with.
    opens_run: bool = False
    #: The id the wire knows it by, when it arrived live (an edit names that one).
    wire_id: str | None = None


@dataclass(frozen=True)
class Ping:
    """A thread moved: someone wrote in it. Carries no prose; the thread does."""

    id: MessageId
    at: datetime
    episode: Episode
    sender: Handle | None
    #: The message that moved it.
    message: MessageId | None


@dataclass(frozen=True)
class Notice:
    """The board moved: a task filed, claimed, resolved, a pull request changed."""

    id: MessageId
    at: datetime
    subkind: str
    key: str
    title: str | None = None
    episode: Episode | None = None
    by: Handle | None = None
    #: What a filed row is (``action``, ``decision``…), per ``board-vocabulary``.
    kind: str | None = None
    #: Who a filed row is for.
    for_: Handle | None = None
    #: What changed upstream (``opened``, ``merged``…), for an ``upstream`` notice.
    change: str | None = None
    #: The pull request, for an ``upstream`` notice.
    ref: str | None = None
    #: Where the pull request is, for an ``upstream`` notice.
    url: str | None = None


@dataclass(frozen=True)
class Raised:
    """A coordination frame the room raises into its chat
    (``contracts/channel-surface.json``): someone joined, a negotiation agreed."""

    id: MessageId
    at: datetime
    type: str
    sender: Handle
    text: str
    episode: Episode | None = None


@dataclass(frozen=True)
class Saved:
    """A memory was written: the hub records every write on the room's wire.
    The stream shows each; the chat, those of a kind the room has on."""

    id: MessageId
    at: datetime
    key: MemoryKey
    #: Who wrote it, when the write says; None for the hub's own.
    by: Handle | None = None
    #: Whether the memory didn't exist before it.
    created: bool = False
    #: Its version after the write, when the write says.
    version: int | None = None
    #: Its first line, which the hub takes for its title.
    title: str | None = None


#: Something that happened in a room, as it arrives: said in its channel or a
#: thread, or raised about it.
Entry = Said | Ping | Notice | Raised | Saved


@dataclass(frozen=True)
class Activity:
    """Someone working right now, from an ``agent_activity`` frame."""

    handle: Handle
    episode: Episode | None
    since: datetime
    #: When it's dropped if nothing is heard from them, so a turn that died
    #: mid-way doesn't stand all afternoon.
    until: datetime


@dataclass(frozen=True)
class ThreadName:
    """What a thread is called: the memory bound to it. A thread several rows
    share (a converged negotiation) has no one name."""

    episode: Episode
    keys: tuple[str, ...]
    title: str | None


@dataclass(frozen=True)
class Replies:
    """What's been said in a thread started from a message."""

    count: int
    last: str | None = None
    last_at: datetime | None = None
    repliers: tuple[Handle, ...] = ()


@dataclass(frozen=True)
class MessageThread:
    """A thread started from a message, drawn under it rather than as pings."""

    key: str
    episode: Episode
    title: str
    #: The message it was started from.
    parent: MessageId
    replies: Replies = field(default_factory=lambda: Replies(0))


class ThreadMessages(StrEnum):
    """How a thread's messages show in the room's chat (the ``thread-message``
    kind of the room's ``chat-events``)."""

    #: None of them.
    OFF = "off"
    #: One line per run from a thread, saying how many it stands for.
    LATEST = "latest"
    #: A line for each.
    EACH = "each"


@dataclass(frozen=True)
class RoomSettings:
    """What the room's chat shows besides what's said in it: the room's
    ``chat-events``, a value for each kind of event (:mod:`.chat_events`)."""

    #: The kinds the room set, to a value the kind takes. Any other kind is
    #: at its default.
    chosen: Mapping[str, str] = field(default_factory=dict, hash=False)

    def value(self, kind: str) -> str:
        """What the room shows of ``kind``: ``on`` or ``off``, or how a
        thread's messages show."""
        return self.chosen.get(kind) or chat_kinds.DEFAULTS[kind]

    def shows(self, kind: str) -> bool:
        return self.value(kind) != "off"

    @property
    def thread_messages(self) -> ThreadMessages:
        return ThreadMessages(self.value("thread-message"))


@dataclass(frozen=True)
class RoomListing:
    name: RoomName
    #: Whether it's this person's own private room.
    private: bool
    #: When anything last happened in it, as the hub says (else when it was made).
    active_at: datetime | None = None
