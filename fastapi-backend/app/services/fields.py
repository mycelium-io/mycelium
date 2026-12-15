# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A row's fields are its memory's frontmatter, and a row action writes them.

The board projects a row as a title plus whatever frontmatter its memory
carries, so every row action but an assignment — a status change, a priority, a
block, a dismissal — is a frontmatter write and nothing else.  This is that
write, and it is the same upsert ``memory set --meta`` goes through: versioned,
indexed, link-parsed, broadcast, and readable in a text editor.

**Assignment is the one axis this refuses.**  ``assignment``, ``owner`` and the
lease's companion keys move under rules a field write does not know — a live
claim is not stealable, an expired one is, and expiry is derived from a clock
rather than written down.  A plain field write setting ``owner`` would forge a
claim that passed none of that, so the reserved keys are refused by name and
pointed at the endpoint that does own them.

**Only a memory has fields.**  Episodes, agents and any other projected row are
read out of state that lives elsewhere, so there is no frontmatter to write and
the refusal says so rather than inventing a file.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from app.services.filesystem import get_room_dir, read_memory_file, unmanaged_meta

if TYPE_CHECKING:
    from collections.abc import Iterable

#: Frontmatter a lease owns.  Frozen in ``contracts/board-vocabulary.json``
#: under ``assignment`` (``field`` + ``companion_fields``) plus the holder itself;
#: ``tests/test_fields.py`` asserts this set against that file.
RESERVED = frozenset(
    {"assignment", "owner", "claimed_at", "ttl_minutes", "assignment_note", "assignment_note_by"}
)

RESERVED_REASON = (
    "assignment moves through the lease endpoints (/assignments/claim, /release, /resolve), "
    "not a field write — a claim has rules a field write cannot check"
)


class FieldError(Exception):
    """A field write the room refuses, with the reason a reader needs."""

    def __init__(self, reason: str, *, status: int = 400, **detail: Any) -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status
        self.detail = detail


def reserved_in(names: Iterable[str]) -> list[str]:
    """Which of ``names`` a lease owns, in a stable order for the message."""
    return sorted(set(names) & RESERVED)


async def upsert_patch(
    room: str,
    key: str,
    meta: dict,
    content: str,
    patch: dict,
    handle: str,
    *,
    notify: bool = True,
    keep_version: bool = False,
    base_version: int | None = None,
) -> dict:
    """Merge ``patch`` into a memory's frontmatter and return the fresh half.

    The single writer behind both a board field write and a assignment lease, so
    the two cannot drift in how a frontmatter change reaches the store.  A
    ``None`` value clears its key, which is how a lease hands a row back.
    ``keep_version`` is for a lease's renewal, which isn't an edit. With
    ``base_version``, the write is refused (409) when the row moved on since
    ``meta`` and ``content`` were read.
    """
    from app.routes.memory import _reconstruct_value, upsert_memories
    from app.schemas import MemoryBatchCreate, MemoryCreate

    payload = MemoryBatchCreate(
        items=[
            MemoryCreate(
                key=key,
                value=_reconstruct_value(meta, content),
                content_text=content or None,
                # Frontmatter changed, prose did not: re-running the embedder
                # over unchanged text would burn a model call per row action. The
                # stored vector is carried forward instead.
                embed=False,
                created_by=handle,
                meta=patch,
                base_version=base_version,
            )
        ]
    )
    written = await upsert_memories(room, payload, notify=notify, keep_version=keep_version)
    return {**unmanaged_meta(meta), **patch, "version": written[0].version}


def _load(room: str, key: str) -> tuple[dict, str]:
    found = read_memory_file(get_room_dir(room), key)
    if found is None:
        raise FieldError(f"no memory '{key}' in this room", status=404, key=key)
    return found


def read(room: str, key: str) -> dict:
    """A row's writable fields as they stand, without changing anything."""
    meta, _ = _load(room, key)
    return {"key": key, "fields": unmanaged_meta(meta), "version": meta.get("version")}


async def write(
    room: str,
    key: str,
    patch: dict,
    handle: str,
    *,
    reassign: bool = False,
    base_version: int | None = None,
) -> dict:
    """Put ``patch`` on the row's frontmatter, refusing what a lease owns.

    With ``base_version``, the write is refused (409) when the memory moved on
    since the writer read it, which is how a reader's tick on a check lands
    only on the version the reader saw.

    Giving a row to someone is holding it for them (#1136), so an ``assignee``
    on a board row moves through :func:`app.services.assignments.reassign`,
    which says who it was taken from. Taking a row someone else holds is
    refused (409, naming them) unless ``reassign`` says it's meant.
    """
    if not patch:
        raise FieldError("no fields to write", status=422, key=key)
    clashes = reserved_in(patch)
    if clashes:
        raise FieldError(RESERVED_REASON, status=422, key=key, reserved=clashes)
    meta, content = _load(room, key)
    # Checked before anything moves, so a stale write changes nothing: not the
    # assignee either, which moves in a write of its own below.
    if base_version is not None and meta.get("version") != base_version:
        raise FieldError(
            f"'{key}' changed since version {base_version}: it's at version "
            f"{meta.get('version')} now, so read it again",
            status=409,
            key=key,
            version=meta.get("version"),
        )
    to = _new_assignee(key, meta, patch)
    if to is not None:
        await _give(room, key, meta, to, handle, reassign=reassign)
        patch = {k: v for k, v in patch.items() if k != "assignee"}
        if not patch:
            return read(room, key)
        meta, content = _load(room, key)
        # The assignee move wrote a version of its own; the rest of this write
        # is guarded against that one, not the version the writer read.
        if base_version is not None:
            base_version = meta.get("version")
    fresh = await upsert_patch(room, key, meta, content, patch, handle, base_version=base_version)
    await _maybe_raise_block_notice(room, key, meta, content, patch, handle)
    return {
        "key": key,
        "fields": {k: v for k, v in fresh.items() if k != "version"},
        "version": fresh.get("version"),
    }


def _new_assignee(key: str, meta: dict, patch: dict) -> str | None:
    """The handle ``patch`` gives an assignable row to, when it changes who the
    row is for. Naming the person it's already for counts only when their hold
    ended without them choosing it (it expired, or the hub released it), so the
    write takes it back. A re-save of a finished row, or of one someone handed
    back, with its own assignee changes nothing."""
    from datetime import UTC, datetime

    from app.services import assignments

    if "assignee" not in patch or not assignments.assignable(key):
        return None
    to = str(patch.get("assignee") or "").lstrip("@").strip()
    if not to:
        return None
    if to != str(meta.get("assignee") or "").lstrip("@"):
        return to
    now = datetime.now(UTC)
    if assignments.settled(meta, now):
        return None
    state = assignments.state_of(meta, now)
    # The hub signs the hold it ends; a hand-back is signed by whoever chose it.
    released_by_hub = (
        state == "released" and meta.get("assignment_note_by") == assignments.RUNTIME_AUTHOR
    )
    return to if state == "expired" or released_by_hub else None


async def _give(room: str, key: str, meta: dict, to: str, by: str, *, reassign: bool) -> None:
    """Give the row to ``to``, refusing to take it from someone else unasked."""
    from datetime import UTC, datetime

    from app.services import assignments

    now = datetime.now(UTC)
    held_by = assignments.holder(meta, now)
    if held_by and held_by != to and not reassign:
        raise FieldError(
            f"'{key}' is held by @{held_by}; reassign it to give it to @{to}",
            status=409,
            key=key,
            owner=held_by,
        )
    await assignments.reassign(room, key, to, by, now)


async def _maybe_raise_block_notice(
    room: str, key: str, meta: dict, content: str, patch: dict, handle: str
) -> None:
    """Tell the room when a field write blocks or unblocks a task.

    Keyed on the blocker field itself, not the status, so it fires exactly when a
    row gains or loses a blocker. A write that leaves ``blocked_by`` where it was
    says nothing, the same restraint a renewal keeps.
    """
    if "blocked_by" not in patch:
        return
    was, now = bool(meta.get("blocked_by")), bool(patch.get("blocked_by"))
    if was == now:
        return

    from app.services.filesystem import EPISODE_META, system_meta
    from app.services.room_channels import manager

    first = next((ln.strip() for ln in (content or "").splitlines() if ln.strip()), key)
    await manager.raise_notice(
        room,
        subkind="blocked" if now else "unblocked",
        key=key,
        title=first.lstrip("# ").strip(),
        episode=system_meta(meta).get(EPISODE_META),
        by=handle.lstrip("@"),
    )
