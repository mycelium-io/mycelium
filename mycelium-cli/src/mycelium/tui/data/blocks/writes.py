# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a reader does with a check or a follow-up, written to the hub.

A tick and a filed task are kept in the memory's frontmatter under one key
(:data:`.interactive.KEY`), one entry per acted-on block matched by its kind
and the fence's text, and written through the fields route: it merges that
key onto the memory as stored, so its text, and every other key, stays as
it is.

Each write is made only at the version the reader read. The memory is read
again first, and a version that moved means someone wrote since: the
reader is told to look again rather than ticking what they didn't see.
The fields write is sent the same version, so the hub refuses it too if a
write lands in between. A follow-up already filed is never filed again.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from mycelium import memory
from mycelium.board import tasks
from mycelium.tui.data.blocks.interactive import KEY
from mycelium.tui.data.blocks.values import items, obj, text
from mycelium.tui.data.pages import meta_of
from mycelium.tui.state.blocks.model import source_key

if TYPE_CHECKING:
    from mycelium.tui.state.blocks.interactive import FollowUp
    from mycelium_backend_client import Client


class Moved(Exception):  # noqa: N818 - it says what happened
    """The memory changed since the reader read it."""


class AlreadyFiled(Exception):  # noqa: N818 - it says what happened
    """The follow-up was filed by someone else since the reader read it."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def tick(  # noqa: PLR0913 - what a tick is
    client: Client, room: str, key: str, *, read: int, source: str, by: str, ticked: bool
) -> None:
    """Tick the check written ``source`` as ``by``, or untick it, at version
    ``read``. Raises :class:`Moved` when the memory changed since."""
    entries = _others(_entries(client, room, key, read), "check", source)
    if ticked:
        entries.append({"source": source_key(source), "kind": "check", "by": by, "at": _now()})
    _write(client, room, key, read, by, entries)


def file(client: Client, room: str, key: str, *, read: int, follow_up: FollowUp, by: str) -> str:
    """File ``follow_up`` as a task for whoever it's for, and record the task
    on its block; the task's key. Raises :class:`Moved` when the memory
    changed since ``read``, and :class:`AlreadyFiled` when it was filed."""
    entries = _entries(client, room, key, read)
    for entry in entries:
        if _is(entry, "follow-up", follow_up.source) and (filed := text(entry.get("task"))):
            raise AlreadyFiled(filed)
    task = tasks.create_task(
        client, room, title=follow_up.title, handle=by, assign=follow_up.reader
    )
    entries = _others(entries, "follow-up", follow_up.source)
    entries.append(
        {
            "source": source_key(follow_up.source),
            "kind": "follow-up",
            "by": by,
            "at": _now(),
            "task": task.key,
        }
    )
    _write(client, room, key, read, by, entries)
    return task.key


def _entries(client: Client, room: str, key: str, read: int) -> list[dict[str, Any]]:
    """The memory's entries as stored now, refusing a version that moved."""
    fresh = memory.read_memory(client, room, key)
    if fresh.version != read:
        raise Moved
    return [dict(obj(e)) for e in items(meta_of(fresh).get(KEY)) if obj(e)]


def _is(entry: dict[str, Any], kind: str, source: str) -> bool:
    return entry.get("kind") == kind and source_key(text(entry.get("source")) or "") == (
        source_key(source)
    )


def _others(entries: list[dict[str, Any]], kind: str, source: str) -> list[dict[str, Any]]:
    """Every entry but the one for this block, each kept as stored."""
    return [e for e in entries if not _is(e, kind, source)]


def _write(  # noqa: PLR0913 - one fields write
    client: Client, room: str, key: str, read: int, by: str, entries: list[dict[str, Any]]
) -> None:
    tasks.write_fields(
        client, room, {"key": key, "handle": by, "fields": {KEY: entries}, "base_version": read}
    )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
