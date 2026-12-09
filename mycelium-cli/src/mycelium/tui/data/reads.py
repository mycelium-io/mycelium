# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The hub's typed reads, turned into the TUI's values (:mod:`..state.model`).

Each read comes in as the generated client's model, so this is where the TUI
meets the spec; a frame off the wire, which has no schema, is
:mod:`.frames`'s.
"""

from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING, Any

from mycelium import message_context
from mycelium.tui.data.frames import conductor_line, episode_in
from mycelium.tui.state.model import (
    Episode,
    Handle,
    Member,
    MemberKind,
    MessageId,
    MessageThread,
    Reaction,
    Replies,
    RoomSettings,
    Said,
    ThreadName,
)

if TYPE_CHECKING:
    from mycelium_backend_client.models import (
        MemorySummaryRead,
        MessageRead,
        RoomMembers,
        RoomSettingRead,
    )

#: Where a thread started from a message keeps its memory.
MESSAGE_THREAD_PREFIX = "threads/"
#: The room setting naming the board moves the chat shows.
BOARD_MOVES_SETTING = "chat-board-moves"


def unset(value: Any) -> Any:
    """``value``, or None for the generated client's ``UNSET``."""
    from mycelium_backend_client.types import Unset

    return None if isinstance(value, Unset) else value


def said(message: MessageRead, room: str) -> Said:
    """A message from the room's history read."""
    metadata = _dict(message.metadata)
    split = message_context.split(message.content)
    return Said(
        id=MessageId(str(message.id)),
        sender=Handle(message.sender_handle),
        at=message.created_at,
        text=split.prose,
        episode=episode_in(room, unset(message.episode)),
        kind=message.message_type,
        context=split.context,
        reactions=tuple(
            Reaction(r.emoji, tuple(Handle(h) for h in r.by))
            for r in unset(message.reactions) or ()
        ),
        edited=unset(message.edited_at) is not None,
        conductor=conductor_line(metadata.get("conductor")),
    )


def names(summaries: list[MemorySummaryRead]) -> tuple[ThreadName, ...]:
    """What each thread is called: the memory bound to it, by the hub's title
    (``memory_title``). A thread several memories share has no one name."""
    bound: dict[str, list[MemorySummaryRead]] = defaultdict(list)
    for summary in summaries:
        episode = unset(summary.episode)
        if episode:
            bound[episode].append(summary)
    return tuple(
        ThreadName(
            Episode(episode),
            tuple(s.key for s in rows),
            rows[0].title if len(rows) == 1 else None,
        )
        for episode, rows in bound.items()
    )


def message_threads(summaries: list[MemorySummaryRead]) -> tuple[MessageThread, ...]:
    """The threads started from a message: a ``threads/`` memory naming the
    message it came from, with what's been said in it."""
    out: list[MessageThread] = []
    for summary in summaries:
        meta = _dict(summary.meta)
        episode = unset(summary.episode)
        parent = meta.get("from")
        if not (summary.key.startswith(MESSAGE_THREAD_PREFIX) and episode and parent):
            continue
        thread = unset(summary.thread)
        replies = (
            Replies(
                unset(thread.replies) or 0,
                unset(thread.last_reply),
                unset(thread.last_reply_at),
                tuple(Handle(h) for h in unset(thread.repliers) or ()),
            )
            if thread
            else Replies(0)
        )
        out.append(
            MessageThread(summary.key, Episode(episode), summary.title, MessageId(parent), replies)
        )
    return tuple(out)


def members(room: RoomMembers) -> tuple[Member, ...]:
    return (
        *(Member(Handle(p.handle), MemberKind.PERSON) for p in room.people),
        *(Member(Handle(a.handle), MemberKind.AGENT, _owner(unset(a.owner))) for a in room.agents),
        *(Member(Handle(e.handle), MemberKind.ENGINE) for e in room.engines),
        *(Member(Handle(o.handle), MemberKind.OTHER) for o in room.others),
    )


def settings(rows: list[RoomSettingRead]) -> RoomSettings:
    found = {row.id: row.value for row in rows}
    moves = found.get(BOARD_MOVES_SETTING)
    if isinstance(moves, list) and all(isinstance(m, str) for m in moves):
        return RoomSettings(board_moves=frozenset(str(m) for m in moves))
    return RoomSettings()


def _dict(model: Any) -> dict[str, Any]:
    """A free-form object the spec leaves open (a message's metadata, a
    memory's frontmatter) as a dict; empty when it's unset or null."""
    to_dict = getattr(model, "to_dict", None)
    return to_dict() if callable(to_dict) else {}


def _owner(value: str | None) -> Handle | None:
    return Handle(value) if value else None
