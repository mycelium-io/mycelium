# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the room's message search answers, read (:mod:`..state.found`,
:mod:`..state.find`). The answer comes back as the hub's JSON
(:func:`mycelium.message_search.search`); a field it leaves out is read as
missing, never guessed."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mycelium import message_context
from mycelium.tui.data.frames import episode_in
from mycelium.tui.state.find import Matches
from mycelium.tui.state.found import Said
from mycelium.tui.state.model import Handle, MemoryKey, MessageId, RoomName


def matches(body: dict[str, Any], query: str, room: RoomName) -> Matches:
    read = body.get("scope")
    scope: dict[str, Any] = read if isinstance(read, dict) else {}
    clauses = [c for c in scope.get("clauses") or () if isinstance(c, dict)]
    found = [s for h in body.get("hits") or () if isinstance(h, dict) and (s := said(h, room))]
    return Matches(
        query=query,
        total=int(body.get("total") or len(found)),
        found=tuple(found),
        scope=tuple(
            f"{'-' if c.get('negate') else ''}{c.get('field')}:{c.get('value')}" for c in clauses
        ),
        problems=tuple(str(p) for p in scope.get("problems") or ()),
    )


def said(hit: dict[str, Any], room: RoomName) -> Said | None:
    message = hit.get("message")
    when = at(message.get("created_at")) if isinstance(message, dict) else None
    if not isinstance(message, dict) or when is None:
        return None
    thread = hit.get("thread")
    return Said(
        message=MessageId(str(message.get("id", ""))),
        by=handle(message.get("sender_handle")),
        at=when,
        text=message_context.split(message.get("content") or "").prose,
        thread=episode_in(room, thread) if thread else None,
        task=MemoryKey(hit["task_key"]) if hit.get("task_key") else None,
        task_title=hit.get("task_title") or None,
        snippet=str(hit.get("snippet") or ""),
    )


def at(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def handle(value: object) -> Handle:
    return Handle(str(value or "").removeprefix("@"))
