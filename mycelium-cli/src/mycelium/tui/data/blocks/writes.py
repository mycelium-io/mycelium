# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a reader does with a check or a follow-up, written to the hub.

A tick and a filed task are kept in the memory's frontmatter under one key
(:data:`.interactive.KEY`), one entry per acted-on block matched by the
fence's text, and written through the fields route: it merges that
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
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import httpx

from mycelium import memory
from mycelium.board import tasks
from mycelium.exceptions import HubError
from mycelium.tui.data.blocks.interactive import KEY
from mycelium.tui.data.blocks.values import items, obj, text
from mycelium.tui.data.pages import meta_of
from mycelium.tui.state.blocks.model import source_key

if TYPE_CHECKING:
    from mycelium.tui.state.blocks.interactive import FollowUp
    from mycelium_backend_client import Client


class Moved(Exception):  # noqa: N818 - it says what happened
    """The memory changed since the reader read it."""


class NotMarked(Exception):  # noqa: N818 - it says what happened
    """The task was filed, but recording it on the page was refused: the
    reader has to be told its key, or filing again makes a second one."""

    def __init__(self, task: str, cause: Exception) -> None:
        super().__init__(task)
        self.task = task
        self.cause = cause

    @property
    def moved(self) -> bool:
        """Whether it was refused because the page changed (a 409)."""
        return getattr(self.cause, "status_code", None) == HTTPStatus.CONFLICT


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
    entries = _entries(client, room, key, read)
    if ticked:
        checked = {"by": by, "at": _now(), "version": read + 1}
        entries = _with(entries, source, checked=checked)
    else:
        entries = _without(entries, source, "checked")
    _write(client, room, key, read, by, entries)


def file(client: Client, room: str, key: str, *, read: int, follow_up: FollowUp, by: str) -> str:
    """File ``follow_up`` as a task for whoever it's for, and record the task
    on its block; the task's key. Raises :class:`Moved` when the memory
    changed since ``read``, :class:`AlreadyFiled` when it was filed, and
    :class:`NotMarked` when the task was filed but recording it was refused."""
    entries = _entries(client, room, key, read)
    for entry in entries:
        if _is(entry, follow_up.source) and (filed := text(obj(entry.get("filed")).get("key"))):
            raise AlreadyFiled(filed)
    task = tasks.create_task(
        client, room, title=follow_up.title, handle=by, assign=follow_up.reader
    )
    filed = {"key": task.key, "by": by, "at": _now()}
    try:
        _write(client, room, key, read, by, _with(entries, follow_up.source, filed=filed))
    except (HubError, httpx.HTTPError) as err:
        raise NotMarked(task.key, err) from err
    return task.key


def _entries(client: Client, room: str, key: str, read: int) -> list[dict[str, Any]]:
    """The memory's entries as stored now, refusing a version that moved."""
    fresh = memory.read_memory(client, room, key)
    if fresh.version != read:
        raise Moved
    return [dict(obj(e)) for e in items(meta_of(fresh).get(KEY)) if obj(e)]


def _is(entry: dict[str, Any], source: str) -> bool:
    return source_key(text(entry.get("source")) or "") == source_key(source)


def _with(entries: list[dict[str, Any]], source: str, **changed: object) -> list[dict[str, Any]]:
    """``entries`` with ``source``'s entry changed, made when it has none.
    Every other entry, and whatever else an entry says, is kept."""
    out = [dict(e) for e in entries]
    for entry in out:
        if _is(entry, source):
            entry.update(changed)
            return out
    return [*out, {"source": source_key(source), **changed}]


def _without(entries: list[dict[str, Any]], source: str, name: str) -> list[dict[str, Any]]:
    """``entries`` with ``name`` taken off ``source``'s entry, and the entry
    dropped once it says nothing else."""
    out: list[dict[str, Any]] = []
    for entry in entries:
        if _is(entry, source):
            entry = {k: v for k, v in entry.items() if k != name}  # noqa: PLW2901
            if set(entry) <= {"source"}:
                continue
        out.append(entry)
    return out


def _write(  # noqa: PLR0913 - one fields write
    client: Client, room: str, key: str, read: int, by: str, entries: list[dict[str, Any]]
) -> None:
    tasks.write_fields(
        client, room, {"key": key, "handle": by, "fields": {KEY: entries}, "base_version": read}
    )


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
