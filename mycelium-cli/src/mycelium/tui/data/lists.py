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

from typing import Any

from mycelium.tui.data import found
from mycelium.tui.state.links import Links, references, web_links
from mycelium.tui.state.model import MemoryKey, RoomName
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
        owner=found.handle(s.get("owner")),
        every=s.get("every") or None,
        cron=s.get("cron") or None,
        check=str(s.get("check") or ""),
        state=str(s.get("state") or ("paused" if s.get("paused") else "active")),
        prompt=str(s.get("prompt") or ""),
        task=MemoryKey(s["task"]) if s.get("task") else None,
        paused_by=found.handle(s["paused_by"]) if s.get("paused_by") else None,
        next_run=found.at(s.get("next_run")),
        last_run=found.at(s.get("last_run")),
        last_result=s.get("last_result") or None,
    )


def links(web: list[dict[str, Any]], refs: list[dict[str, Any]], room: RoomName) -> Links:
    """The two lists from the hits for ``has:link`` and for ``has:ref``."""
    return Links(
        web=web_links([s for h in web if (s := found.said(h, room))]),
        refs=references([s for h in refs if (s := found.said(h, room))]),
    )
