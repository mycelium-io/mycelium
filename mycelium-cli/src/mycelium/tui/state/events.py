# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What can happen to a room, as the reducer (:mod:`.room`) takes it.

The history read, the live stream and the person's own writes all arrive as
these, so there is one path into the state and one place that orders and
dedupes.
"""

from __future__ import annotations

from dataclasses import dataclass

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
    RoomName,
    RoomSettings,
    Said,
    ThreadName,
)
from mycelium.tui.state.schedules import Schedule


@dataclass(frozen=True)
class Loaded:
    """A room read from the hub: its channel's newest page and what names it."""

    room: RoomName
    entries: tuple[Entry, ...]
    members: tuple[Member, ...]
    names: tuple[ThreadName, ...]
    message_threads: tuple[MessageThread, ...]
    settings: RoomSettings
    #: What waits on the person; None with no handle, or when the hub wouldn't say.
    waiting: tuple[Waiting, ...] | None = None
    #: Every memory's key, so one a message names bare links to it.
    memory_keys: frozenset[MemoryKey] = frozenset()


@dataclass(frozen=True)
class RosterLoaded:
    """Who's in the room and what each is doing, while the agents peek is open."""

    room: RoomName
    roster: Roster


@dataclass(frozen=True)
class SchedulesLoaded:
    """The room's schedules, while the schedules peek is open."""

    room: RoomName
    schedules: tuple[Schedule, ...]


@dataclass(frozen=True)
class LinksLoaded:
    """What the room's messages pointed at, when the links peek opens."""

    room: RoomName
    links: Links


@dataclass(frozen=True)
class BoardLoaded:
    """The board read, with what waits on the person, while the board is open."""

    room: RoomName
    board: Board
    waiting: tuple[Waiting, ...] | None


@dataclass(frozen=True)
class WaitingLoaded:
    """What waits on the person read again, for the status line's count."""

    room: RoomName
    waiting: tuple[Waiting, ...]


@dataclass(frozen=True)
class SettingsLoaded:
    """The room's settings read again, after one was written."""

    room: RoomName
    settings: RoomSettings


@dataclass(frozen=True)
class MemoryChanged:
    """A memory was written (the hub's ``memory_changed``): a board row among
    them, or the page open in the peek. Whatever shows it is read again."""

    key: MemoryKey | None = None


@dataclass(frozen=True)
class PageLoaded:
    """A memory read for the peek, with its links."""

    room: RoomName
    page: Page


@dataclass(frozen=True)
class LoadFailed:
    room: RoomName
    reason: str


@dataclass(frozen=True)
class ThreadLoaded:
    """One thread's messages, read when it's opened."""

    episode: Episode
    said: tuple[Said, ...]


@dataclass(frozen=True)
class Arrived:
    """A frame off the live stream, or the person's own message coming back."""

    entry: Entry


@dataclass(frozen=True)
class Reacted:
    """Someone put an emoji on a message, or took it off. Live, a reaction is a
    frame of its own; on a read the hub has already folded it in."""

    #: The message, by the id the history read gives it.
    message: MessageId | None
    #: The message, by the id the wire gives it.
    wire_id: str | None
    emoji: str
    by: Handle
    on: bool


@dataclass(frozen=True)
class Amended:
    """Someone edited their own message."""

    #: The message edited, by either of its ids.
    target: str
    by: Handle
    text: str
    #: The same message's read id, which a message read from history is known
    #: by (``amends_read_id`` on the frame); ``target`` is its wire id.
    read_target: str | None = None


@dataclass(frozen=True)
class Working:
    activity: Activity


@dataclass(frozen=True)
class Done:
    handle: Handle


@dataclass(frozen=True)
class FeedChanged:
    """The live stream connected, or dropped and is dialing again."""

    up: bool


@dataclass(frozen=True)
class Problem:
    """Something went wrong that the room's state doesn't otherwise show (a
    thread that couldn't be read)."""

    reason: str


@dataclass(frozen=True)
class Told:
    """Something the person did went through, said quietly under the chat
    (a command's outcome: "Saved context/plan."); None clears it."""

    said: str | None


@dataclass(frozen=True)
class SendFailed:
    reason: str
    #: What was written, so the composer can have it back.
    draft: str


Event = (
    Loaded
    | BoardLoaded
    | RosterLoaded
    | SchedulesLoaded
    | LinksLoaded
    | WaitingLoaded
    | SettingsLoaded
    | MemoryChanged
    | PageLoaded
    | LoadFailed
    | ThreadLoaded
    | Arrived
    | Reacted
    | Amended
    | Working
    | Done
    | FeedChanged
    | Problem
    | Told
    | SendFailed
)
