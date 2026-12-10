# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's schedules and links from the hub's answers
(:mod:`..state.schedules`, :mod:`..state.links`).

Both come back as JSON rather than typed models: the CLI's request functions
for them (:mod:`mycelium.schedules`, :func:`mycelium.message_search.search`)
hand back the hub's body as it is. A field the hub leaves out is read as
missing, never guessed.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from mycelium import message_context
from mycelium.tui.data.frames import episode_in
from mycelium.tui.state.links import Links, Said, references, web_links
from mycelium.tui.state.model import Handle, MemoryKey, MessageId, RoomName
from mycelium.tui.state.schedules import Schedule

#: Search's page, and the most messages read for each list: a few pages, as
#: the app reads them (``LINK_MESSAGES``).
LINK_PAGE = 200
LINK_MESSAGES = 600


def schedules(body: dict[str, Any]) -> tuple[Schedule, ...]:
    return tuple(_schedule(s) for s in body.get("schedules") or () if isinstance(s, dict))


def _schedule(s: dict[str, Any]) -> Schedule:
    return Schedule(
        name=str(s.get("name", "")),
        owner=_handle(s.get("owner")),
        every=s.get("every") or None,
        cron=s.get("cron") or None,
        check=str(s.get("check") or ""),
        state=str(s.get("state") or ("paused" if s.get("paused") else "active")),
        prompt=str(s.get("prompt") or ""),
        task=MemoryKey(s["task"]) if s.get("task") else None,
        paused_by=_handle(s["paused_by"]) if s.get("paused_by") else None,
        next_run=_at(s.get("next_run")),
        last_run=_at(s.get("last_run")),
        last_result=s.get("last_result") or None,
    )


def links(web: list[dict[str, Any]], refs: list[dict[str, Any]], room: RoomName) -> Links:
    """The two lists from the hits for ``has:link`` and for ``has:ref``."""
    return Links(
        web=web_links([s for h in web if (s := said(h, room))]),
        refs=references([s for h in refs if (s := said(h, room))]),
    )


def said(hit: dict[str, Any], room: RoomName) -> Said | None:
    message = hit.get("message")
    at = _at(message.get("created_at")) if isinstance(message, dict) else None
    if not isinstance(message, dict) or at is None:
        return None
    thread = hit.get("thread")
    return Said(
        message=MessageId(str(message.get("id", ""))),
        by=_handle(message.get("sender_handle")),
        at=at,
        text=message_context.split(message.get("content") or "").prose,
        thread=episode_in(room, thread) if thread else None,
        task=MemoryKey(hit["task_key"]) if hit.get("task_key") else None,
        task_title=hit.get("task_title") or None,
    )


def _at(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _handle(value: object) -> Handle:
    return Handle(str(value or "").removeprefix("@"))
