# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Which external things a room is already talking about, and where it says so.

A room never declares "watch this pull request". Someone writes a plan task that
says ``land the custody seam: mycelium-io/mycelium#504``, and the reference is
already there. This module reads the room's own text and asks the registered
providers what they recognize in it, so tracking is a consequence of writing
normally rather than a per-row setting somebody has to remember.

**The app still knows no syntax.** Nothing here matches ``#504`` or an issue URL;
``StatusRuntime.claims`` asks each provider what it claims, and a provider is the
only thing that knows its own shapes. Teaching the hub about Jira ticket keys is
adding a provider, not editing this file.

**Origins are ids a surface already has.** A ref is discovered *somewhere*, and
the surface needs to put the answer where it was mentioned. A row is
``memory:{key}`` (or ``plan:{task_id}``), the ids the board projections build,
and a message is ``message:{id}``, the id the room's history read gives it. So a
surface attaches an answer by matching an id it already has rather than
re-parsing the text itself. One row can mention two pull requests, and one pull
request can be mentioned by three rows and a dozen messages; both are ordinary,
so this is a many-to-many and neither side is collapsed here.

**The whole room is read, within a window.** The rows, and every message in the
channel and the threads from the last ``MESSAGE_WINDOW`` (at most
``MESSAGE_LIMIT`` of them), so a pull request linked in the chat is followed as
one on a row is.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from app.services.filesystem import (
    EPISODE_META,
    list_memory_files,
    room_exists,
    room_path,
    system_meta,
)

if TYPE_CHECKING:
    from app.services.status.runtime import StatusRuntime
    from app.services.status.types import Ref

#: Memory namespaces the board treats as live work, and so the only ones worth
#: scanning. Frozen in ``contracts/board-vocabulary.json`` as ``live_namespaces``
#: and mirrored by both board projections; a memory outside them is reference
#: material, not something anybody is waiting on.
LIVE_NAMESPACES = ("decisions", "status", "work", "failed")

#: Most memories to scan in one pass. A room with ten thousand memories should
#: cost a bounded read, and the rows a board shows are the recent ones anyway.
SCAN_LIMIT = 500

#: Fenced blocks and inline code spans in a message. A reference written as
#: code in a thread is an example or a quotation (``acme/transit#12`` in a review),
#: not the row's pull request.
_CODE = re.compile(r"```.*?(?:```|\Z)|`[^`\n]*`", re.DOTALL)


@dataclass(frozen=True, slots=True)
class DiscoveredRefs:
    """One external reference, and every row and message in the room that mentions it."""

    ref: Ref
    origins: tuple[str, ...] = field(default=())


def discover(
    room_name: str, runtime: StatusRuntime, now: datetime | None = None
) -> list[DiscoveredRefs]:
    """Every ref the room's text mentions, each with the row ids that mention it.

    Ordered by first appearance so a caller that truncates keeps the plan's own
    ordering rather than a hash order.
    """
    found: dict[Ref, list[str]] = {}
    order: list[Ref] = []

    def note(text: str, origin: str) -> None:
        if not text:
            return
        for ref in runtime.claims(text):
            if ref not in found:
                found[ref] = []
                order.append(ref)
            if origin not in found[ref]:
                found[ref].append(origin)

    # A room deleted since it was listed has nothing to discover, and looking it
    # up must not make its folder again: a room is its folder.
    if not room_exists(room_name):
        return []
    room_dir = room_path(room_name)
    threads: dict[str, str] = {}
    for namespace in LIVE_NAMESPACES:
        for key, meta, content in list_memory_files(room_dir, prefix=namespace, limit=SCAN_LIMIT):
            # The key is scanned too: a memory filed as `work/pr-504` names the
            # thing it is about in its own name as often as in its body.
            note(f"{key}\n{content}", f"memory:{key}")
            episode = system_meta(meta).get(EPISODE_META)
            if episode:
                threads[str(episode)] = key

    # Everything said in the room links too: the channel, and every thread. A
    # message is its own origin, so its answer can be shown where it was said,
    # and a message in a row's thread is the row's as well: the PR is usually
    # announced there ("PR is up: …"), and nobody should have to copy it into
    # the body. Code in a message is left out; the row's own text is read whole.
    for said in _messages(room_name, now):
        text = _CODE.sub(" ", said.text)
        row = threads.get(said.episode) if said.episode else None
        if row is not None:
            note(text, f"memory:{row}")
        note(text, f"{MESSAGE_ORIGIN}{said.id}")

    return [DiscoveredRefs(ref=ref, origins=tuple(found[ref])) for ref in order]


#: A message as an origin: ``message:<id>``, the id the room's history read
#: gives it, so the app finds it on a message it already has.
MESSAGE_ORIGIN = "message:"

#: How far back the room's messages are read on each pass: the newest ones, no
#: older than this and no more of them than ``MESSAGE_LIMIT``. A link from
#: months ago is one nobody is waiting on, and every pass (the minute's sweep,
#: each board read) stays a bounded read of the transcript held in memory.
MESSAGE_WINDOW = timedelta(days=30)
MESSAGE_LIMIT = 5000


@dataclass(frozen=True, slots=True)
class _Said:
    id: str
    episode: str | None
    text: str


def _messages(room_name: str, now: datetime | None = None) -> list[_Said]:
    """What was said in the room recently, newest last: its channel and every
    thread, within ``MESSAGE_WINDOW`` and ``MESSAGE_LIMIT``. Empty when the room
    has no channel up (a test, or a hub still starting); the rows' own text is
    still discovered."""
    from app.services import message_format
    from app.services.persister import _conversational_text, read_id, record_episode
    from app.services.room_channels import manager

    managed = manager.get(room_name)
    if managed is None or managed.persister is None:
        return []
    since = (now or datetime.now(UTC)) - MESSAGE_WINDOW
    said: list[_Said] = []
    for record in reversed(managed.persister.log.records):
        if len(said) >= MESSAGE_LIMIT:
            break
        at = _recorded_at(record.recorded_at)
        if at is not None and at < since:
            break
        text = _conversational_text(record.content)
        if not text:
            continue
        episode = record_episode(record)
        if message_format.is_live_episode(room_name, episode):
            episode = None
        said.append(_Said(id=str(read_id(record)), episode=episode, text=text))
    said.reverse()
    return said


def _recorded_at(raw: str | None) -> datetime | None:
    try:
        at = datetime.fromisoformat((raw or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)
