# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Search everything, as the TUI holds an answer: the scope the hub read in
the query, and one ranked list of what matched (``GET /search``, as the app's
search reads it, ``lib/search.ts``)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from mycelium.tui.state.model import RoomName


class HitKind(StrEnum):
    """What a hit is. ``UNKNOWN`` is a kind a newer hub sends that this
    TUI doesn't know yet: it's listed, and choosing it does nothing."""

    ROOM = "room"
    AGENT = "agent"
    EPISODE = "episode"
    MEMORY = "memory"
    MESSAGE = "message"
    UNKNOWN = "unknown"

    @classmethod
    def _missing_(cls, value: object) -> HitKind:
        del value
        return cls.UNKNOWN


#: What each kind is called on a row, in the app's words (``TYPE_LABELS``).
LABELS = {
    HitKind.ROOM: "room",
    HitKind.AGENT: "member",
    HitKind.EPISODE: "episode",
    HitKind.MEMORY: "memory",
    HitKind.MESSAGE: "message",
    HitKind.UNKNOWN: "",
}


@dataclass(frozen=True)
class Hit:
    kind: HitKind
    room: RoomName
    #: What to go by: a memory's key, a message's id, a room's name, a
    #: member's handle, an episode's short id.
    id: str
    title: str
    subtitle: str = ""


@dataclass(frozen=True)
class Found:
    query: str
    #: The scope the hub read, as the app's chips say it: ``#dependencies``,
    #: ``@carol``, ``memory:``, ``kind:decision``.
    scope: tuple[str, ...] = ()
    hits: tuple[Hit, ...] = ()
