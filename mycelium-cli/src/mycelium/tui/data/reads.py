# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The hub's typed reads, turned into the TUI's values (:mod:`..state.model`).

Each read comes in as the generated client's model, so this is where the TUI
meets the spec; a frame off the wire, which has no schema, is
:mod:`.frames`'s.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from mycelium import message_context
from mycelium.message_format import frame_kind
from mycelium.tui.data.frames import CHAT_TYPES, conductor_line, episode_in
from mycelium.tui.render.markdown import first_line
from mycelium.tui.state.board import (
    Board,
    Epic,
    Latest,
    Part,
    PartState,
    Waiting,
    WaitingKind,
)
from mycelium.tui.state.model import (
    Episode,
    Handle,
    Member,
    MemberKind,
    MemoryKey,
    MessageId,
    MessageThread,
    Reaction,
    Replies,
    RoomListing,
    RoomName,
    RoomSettings,
    Said,
    ThreadMessages,
    ThreadName,
)
from mycelium.tui.state.search import Found, Hit, HitKind

if TYPE_CHECKING:
    from mycelium_backend_client.models import (
        BoardEpic,
        BoardPart,
        BoardRead,
        LatestLine,
        MemorySummaryRead,
        MessageRead,
        RoomMembers,
        RoomRead,
        RoomSettingRead,
        SearchResponse,
        WaitingItem,
        WaitingRead,
    )

#: Where a thread started from a message keeps its memory.
MESSAGE_THREAD_PREFIX = "threads/"
#: The room setting saying what the chat shows besides what's said in it: a
#: map from each kind of event to its value (``contracts/chat-events.json``).
CHAT_EVENTS_SETTING = "chat-events"
THREAD_MESSAGES_KIND = "thread-message"
#: The board kinds the chat follows: a board notice's subkind, by its own name.
BOARD_KINDS = frozenset(
    {
        "filed",
        "claimed",
        "released",
        "resolved",
        "blocked",
        "unblocked",
        "expired",
        "quiet",
        "floor",
    }
)
#: A pull request change's kind, by the change's own name.
PR_KINDS = {
    "opened": "pr-opened",
    "review_requested": "pr-review-requested",
    "approved": "pr-approved",
    "changes_requested": "pr-changes-requested",
    "ci_failed": "pr-ci-failed",
    "ci_passed": "pr-ci-passed",
    "merged": "pr-merged",
    "closed": "pr-closed",
}
#: Where the room's settings are kept as memories: a write there changes one.
SETTINGS_PREFIX = "settings/"


def unset(value: Any) -> Any:
    """``value``, or None for the generated client's ``UNSET``."""
    from mycelium_backend_client.types import Unset

    return None if isinstance(value, Unset) else value


def talk(messages: list[MessageRead], room: str) -> tuple[Said, ...]:
    """What was said, from a history read. The read has everything the room
    recorded, memory writes and commits among them; those come from the wire
    replay (:mod:`.frames`), which reads their envelopes."""
    return tuple(
        said(m, room)
        for m in messages
        if m.message_type in CHAT_TYPES or frame_kind(m.message_type) == "exchange"
    )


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


def recent_rooms(listed: list[RoomRead]) -> list[RoomListing]:
    """The rooms, the one active last first, as the app's sidebar orders them:
    by the hub's ``last_activity``, else when the room was made."""
    rooms = [
        RoomListing(
            RoomName(r.name), not r.is_public, _aware(unset(r.last_activity) or r.created_at)
        )
        for r in listed
    ]
    by_name = sorted(rooms, key=lambda r: r.name)
    return sorted(by_name, key=lambda r: r.active_at or _NEVER, reverse=True)


#: Before any room was active, for one the hub gives no time for.
_NEVER = datetime.min.replace(tzinfo=UTC)


def _aware(at: datetime | None) -> datetime | None:
    """A time the hub gave without a zone is UTC, as it keeps its times."""
    return at.replace(tzinfo=UTC) if at is not None and at.tzinfo is None else at


def settings(rows: list[RoomSettingRead]) -> RoomSettings:
    """The parts of the room's ``chat-events`` the chat follows: board moves,
    thread messages and pull request changes. A kind the hub gave a value it
    doesn't take keeps its default."""
    value = next((row.value for row in rows if row.id == CHAT_EVENTS_SETTING), None)
    default = RoomSettings()
    if not isinstance(value, dict):
        return default
    chosen = {str(k): v for k, v in value.items()}
    threads = chosen.get(THREAD_MESSAGES_KIND)
    return RoomSettings(
        board_moves=_on(chosen, {k: k for k in BOARD_KINDS}, default.board_moves),
        thread_messages=(
            ThreadMessages(threads) if threads in set(ThreadMessages) else default.thread_messages
        ),
        pr_changes=_on(chosen, PR_KINDS, default.pr_changes),
    )


def _on(chosen: dict[str, Any], kinds: dict[str, str], default: frozenset[str]) -> frozenset[str]:
    """The names whose kind is on: a kind set to anything but on or off keeps
    its default."""
    out = set()
    for name, kind in kinds.items():
        value = chosen.get(kind)
        if value == "on" or (value not in ("on", "off") and name in default):
            out.add(name)
    return frozenset(out)


def _dict(model: Any) -> dict[str, Any]:
    """A free-form object the spec leaves open (a message's metadata, a
    memory's frontmatter) as a dict; empty when it's unset or null."""
    to_dict = getattr(model, "to_dict", None)
    return to_dict() if callable(to_dict) else {}


def _owner(value: str | None) -> Handle | None:
    return Handle(value) if value else None


def board(read: BoardRead) -> Board:
    """The board as the hub worked it out."""
    return Board(
        epics=tuple(_epic(e) for e in read.epics),
        tasks=tuple(_part(t) for t in read.tasks),
    )


def waiting(read: WaitingRead) -> tuple[Waiting, ...]:
    """What waits on the person, in the hub's order."""
    return tuple(_waiting(w) for w in read.items)


def _part(part: BoardPart | BoardEpic) -> Part:
    episode = unset(part.episode)
    return Part(
        key=MemoryKey(part.key),
        title=part.title,
        state=PartState(str(part.state)),
        episode=Episode(episode) if episode else None,
        holder=_owner(_bare(unset(part.holder))),
        assignee=_owner(_bare(unset(part.assignee))),
        waiting_on=tuple(unset(part.waiting_on) or ()),
        blocked_by=unset(part.blocked_by),
        latest=_latest(unset(part.latest)),
        updated_at=_stamp(unset(part.updated_at)),
    )


def _epic(epic: BoardEpic) -> Epic:
    return Epic(
        part=_part(epic),
        done=epic.done,
        total=epic.total,
        lead=_owner(_bare(unset(epic.lead))),
        path=tuple(_part(p) for p in unset(epic.path) or ()),
        steps=tuple(tuple(step) for step in unset(epic.steps) or ()),
    )


def _waiting(item: WaitingItem) -> Waiting:
    episode, sender = unset(item.episode), unset(item.sender)
    ask_kind = unset(item.ask_kind)
    return Waiting(
        kind=WaitingKind(str(item.kind)),
        key=unset(item.key),
        title=unset(item.title),
        episode=Episode(episode) if episode else None,
        sender=_owner(_bare(sender)),
        text=unset(item.text),
        ask_kind=str(ask_kind) if ask_kind else None,
    )


def _latest(line: LatestLine | None) -> Latest | None:
    if line is None:
        return None
    return Latest(Handle(_bare(line.sender) or line.sender), line.text, _stamp(unset(line.at)))


def _stamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _bare(handle: str | None) -> str | None:
    return handle.removeprefix("@") if handle else None


def found(answer: SearchResponse) -> Found:
    """The hub's answer to a search: its scope as chips, then its hits."""
    scope = answer.scope
    chips = (
        *(f"#{r}" for r in unset(scope.rooms) or ()),
        *(f"@{a}" for a in unset(scope.actors) or ()),
        *(f"{t.value}:" for t in unset(scope.types) or ()),
        *(f"kind:{k}" for k in unset(scope.kinds) or ()),
    )
    hits = tuple(
        Hit(
            HitKind(h.type_.value),
            RoomName(h.room),
            h.id,
            first_line(h.title) or h.id,
            unset(h.subtitle) or "",
        )
        for h in unset(answer.results) or ()
    )
    return Found(answer.query, chips, hits)
