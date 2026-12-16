# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Frames off the wire, turned into the TUI's values and events.

The history replay and the live stream send the same frame
(``persister.bus_frame``), and the spec gives it no schema, so it's read with
:mod:`mycelium.message_format`, the CLI's copy of the envelope rules. Nothing
here raises on a frame it can't read: it gives None, and the frame isn't drawn.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from typing import Any

from mycelium import message_context
from mycelium.live_view import describe_line
from mycelium.message_format import (
    envelope_of,
    frame_kind,
    is_room_episode,
    notice_of,
    payload_data_of,
    ping_of,
)
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import (
    Activity,
    Entry,
    Episode,
    Handle,
    MemoryKey,
    MessageId,
    Notice,
    Ping,
    Raised,
    Said,
    Saved,
)

#: Message types that are someone talking (``CHAT_TYPES`` in ``lib/room-events.ts``).
CHAT_TYPES = frozenset({"broadcast", "direct", "announce", "delegate"})
#: The frame the hub raises while someone works (``lib/activity.ts``).
ACTIVITY_TYPE = "agent_activity"
#: How long someone counts as working with nothing heard, when a frame says no
#: time of its own; the hub's is 90 seconds.
ACTIVITY_TTL = timedelta(seconds=90)

#: What a frame can turn into.
Framed = Entry | ev.Reacted | ev.Amended | ev.Working | ev.Done | ev.MemoryChanged

#: How the hub's record of a memory write begins its text, before the key.
SAVED_TEXT = "memory updated → "

#: The frame the hub raises when a memory is written: a board row among them.
MEMORY_CHANGED_TYPE = "memory_changed"

#: The frame the hub raises when a member leaves (``routes/sessions.py``).
LEAVE_TYPE = "coordination_leave"


def frame(raw: dict[str, Any], room: str, now: datetime) -> Framed | None:
    """One frame off the wire or the live stream, or None for one the TUI
    doesn't draw (a keepalive, a tick, presence)."""
    mtype = raw.get("message_type") or raw.get("type")
    if mtype == ACTIVITY_TYPE:
        return _activity(raw, room, now)
    if mtype == MEMORY_CHANGED_TYPE:
        key = raw.get("key")
        return ev.MemoryChanged(MemoryKey(key) if isinstance(key, str) and key else None)
    if not isinstance(mtype, str) or not isinstance(raw.get("created_at"), str):
        return None
    content = _content(raw.get("content"))
    at = datetime.fromisoformat(raw["created_at"])
    ident = MessageId(str(raw.get("read_id") or raw.get("id") or f"{raw['created_at']}:{mtype}"))
    sender = Handle(str(raw.get("sender_handle") or "system"))
    kind = frame_kind(mtype)
    if kind == "exchange" and content is not None:
        return _exchange(raw, room, content, ident, sender, at)
    if kind == "commit" and content is not None:
        return _commit(room, content, ident, sender, at)
    if kind == "knowledge" and content is not None:
        return _saved(content, ident, sender, at)
    if mtype == "coordination_join" and content is not None:
        who = content.get("handle") or sender
        intent = content.get("intent")
        text = f"{who} joined" + (f": {intent}" if intent else "")
        return Raised(ident, at, mtype, sender, text, _episode(room, raw, content))
    if mtype == LEAVE_TYPE:
        # The hub raises a leave on the live stream alone, with no content.
        who = _handle(raw.get("agent_handle"))
        return Raised(ident, at, mtype, sender, f"{who} left") if who else None
    if mtype == "coordination_consensus" and content is not None:
        return Raised(ident, at, mtype, sender, _agreed(content), _episode(room, raw, content))
    if mtype in CHAT_TYPES and isinstance(raw.get("content"), str):
        split = message_context.split(raw["content"])
        return Said(
            ident,
            sender,
            at,
            split.prose,
            episode_in(room, raw.get("episode")),
            mtype,
            split.context,
            wire_id=raw.get("id"),
        )
    return None


def _content(value: Any) -> dict[str, Any] | None:
    """A frame's content as a dict: the hub sends it as JSON text or as an object."""
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _exchange(  # noqa: PLR0913 - one frame's parts, read once by frame()
    raw: dict[str, Any],
    room: str,
    content: dict[str, Any],
    ident: MessageId,
    sender: Handle,
    at: datetime,
) -> Framed | None:
    header = envelope_of(content).get("header") or {}
    parents = (header.get("message") or {}).get("parents") or []
    parent = parents[0] if parents and isinstance(parents[0], str) else None
    ping = ping_of(content)
    if ping is not None:
        episode = ping.get("episode")
        if not isinstance(episode, str) or not episode:
            return None
        return Ping(
            ident,
            at,
            Episode(episode),
            _handle(ping.get("sender")),
            MessageId(ping["message"]) if isinstance(ping.get("message"), str) else None,
        )
    notice = notice_of(content)
    if notice is not None:
        return _notice(notice, ident, at)
    subkind = header.get("subkind")
    if subkind == "reaction":
        reaction = content.get("reaction")
        if not isinstance(reaction, dict) or not isinstance(reaction.get("emoji"), str):
            return None
        message = reaction.get("message")
        return ev.Reacted(
            MessageId(message) if isinstance(message, str) else None,
            parent,
            reaction["emoji"],
            sender,
            reaction.get("on") is not False,
        )
    if subkind == "amend" and parent is not None:
        read_target = raw.get("amends_read_id")
        return ev.Amended(
            parent,
            sender,
            message_context.split(_text_of(content)).prose,
            read_target if isinstance(read_target, str) else None,
        )
    text = _text_of(content)
    if not text.strip():
        return None
    split = message_context.split(text)
    episode = _episode(room, raw, content)
    conductor = payload_data_of(content).get("conductor")
    return Said(
        ident,
        sender,
        at,
        split.prose,
        episode,
        "direct" if raw.get("recipient_handle") else "broadcast",
        split.context,
        conductor=conductor_line(conductor),
        opens_run=opens_run(conductor),
        wire_id=raw.get("id"),
    )


def _text_of(content: dict[str, Any]) -> str:
    """What a frame says, from its text field, as the app reads it
    (``room-stream.ts``). Not :func:`human_text_of`: that joins every string
    in a frame with no text, for an agent's turn, which on screen is noise."""
    for name in ("content", "text"):
        value = content.get(name)
        if isinstance(value, str):
            return value
    return ""


def _saved(content: dict[str, Any], ident: MessageId, sender: Handle, at: datetime) -> Saved | None:
    """A memory write the hub recorded (``routes/memory.py``): the key it
    carries, else the one its text names, and who wrote it. A write made over
    no version (``base_version`` null) made the memory."""
    data = payload_data_of(content)
    key = data.get("key")
    if not isinstance(key, str) or not key:
        said = content.get("content")
        named = isinstance(said, str) and said.startswith(SAVED_TEXT)
        key = said.removeprefix(SAVED_TEXT).strip() if named else ""
    if not key:
        return None
    by = _handle(data.get("updated_by")) or _handle(data.get("created_by"))
    version = data.get("version")
    body = data.get("content")
    return Saved(
        ident,
        at,
        MemoryKey(key),
        by or (None if sender == "system" else sender),
        created="base_version" in data and data["base_version"] is None,
        version=version if isinstance(version, int) else None,
        title=title_of(body) if isinstance(body, str) else None,
    )


#: The most of a memory's first line its title takes, in characters
#: (``max_chars`` in ``contracts/memory-title.json``).
TITLE_MOST = 120


def title_of(text: str) -> str | None:
    """What a memory's text calls it, as the hub names it
    (``contracts/memory-title.json``): its first line that isn't blank or
    ``---``, less a heading's ``#``s, cut at :data:`TITLE_MOST` characters."""
    line = next((line.strip() for line in text.splitlines() if line.strip() not in {"", "---"}), "")
    return re.sub(r"^#+\s*", "", line)[:TITLE_MOST] or None


def _notice(data: dict[str, Any], ident: MessageId, at: datetime) -> Notice:
    def text(name: str) -> str | None:
        value = data.get(name)
        return value if isinstance(value, str) and value else None

    episode = text("episode")
    return Notice(
        id=ident,
        at=at,
        subkind=data["subkind"],
        key=data["key"],
        title=text("title"),
        episode=Episode(episode) if episode else None,
        by=_handle(text("by")),
        kind=text("kind"),
        for_=_handle(text("for")),
        change=text("change"),
        ref=text("ref"),
        url=text("url"),
    )


def _commit(
    room: str, content: dict[str, Any], ident: MessageId, sender: Handle, at: datetime
) -> Raised:
    """A commit, as the app reads it: the close of a run or a negotiation."""
    header = envelope_of(content).get("header") or {}
    data = payload_data_of(content)
    line = conductor_line(data.get("conductor"))
    text = line or _agreed({**data, "broken": header.get("subkind") == "rejected"})
    episode = episode_in(room, (header.get("message") or {}).get("episode"))
    return Raised(ident, at, "coordination_consensus", sender, text, episode)


def _agreed(data: dict[str, Any]) -> str:
    if data.get("broken") is True:
        return "No agreement"
    assignments = data.get("assignments")
    terms = (
        ", ".join(f"{k}={v}" for k, v in assignments.items())
        if isinstance(assignments, dict)
        else ""
    )
    tasks = data.get("tasks")
    if isinstance(tasks, list) and tasks:
        terms += f" · compiled → {len(tasks)} {'row' if len(tasks) == 1 else 'rows'}"
    return f"Agreed: {terms}" if terms else "Agreed"


def _activity(raw: dict[str, Any], room: str, now: datetime) -> ev.Working | ev.Done | None:
    handle = raw.get("handle")
    if not isinstance(handle, str) or raw.get("state") not in {"responding", "done"}:
        return None
    who = Handle(handle.removeprefix("@").lower())
    if raw["state"] == "done":
        return ev.Done(who)
    ttl = raw.get("ttl_s")
    span = timedelta(seconds=ttl) if isinstance(ttl, int | float) and ttl > 0 else ACTIVITY_TTL
    # The room's own episode is the chat, None, as a message's is.
    return ev.Working(Activity(who, episode_in(room, raw.get("episode")), now, now + span))


def _episode(room: str, raw: dict[str, Any], content: dict[str, Any]) -> Episode | None:
    header = envelope_of(content).get("header") or {}
    return episode_in(room, raw.get("episode") or (header.get("message") or {}).get("episode"))


def episode_in(room: str, episode: Any) -> Episode | None:
    """The thread ``episode`` names, or None for the room's own live episode
    (either prefix, ``message_format.is_room_episode``)."""
    if not isinstance(episode, str) or not episode or is_room_episode(room, episode):
        return None
    return Episode(episode)


def conductor_line(line: Any) -> str | None:
    return describe_line(line) if isinstance(line, dict) and line.get("event") else None


def opens_run(line: Any) -> bool:
    """Whether a conductor post's line is the one its run opens with."""
    return isinstance(line, dict) and line.get("event") == "open"


def _handle(value: Any) -> Handle | None:
    return Handle(value.removeprefix("@")) if isinstance(value, str) and value else None
