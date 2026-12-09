# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Memory history API: every version of a memory the room retained.

GET  /rooms/{room}/memory-history?key=…                   — a memory's versions, oldest first
GET  /rooms/{room}/memory-history/version?key=…&version=N — one version, as a memory read
POST /rooms/{room}/memory-history/restore                 — write a version back as the newest

A sibling router rather than routes under ``/memory``, whose ``{key:path}``
catch-all would swallow a suffix. The versions themselves are retained by the
store (``services/memory_history.py``) on every write and delete.
"""

from fastapi import APIRouter, HTTPException, Query, Request

from app.routes.memory import (
    _guard_manifest,
    _memory_read_from_file,
    _reconstruct_value,
    upsert_memories,
)
from app.schemas import (
    MemoryBatchCreate,
    MemoryCreate,
    MemoryHistoryRead,
    MemoryRead,
    MemoryRestore,
    MemoryVersionRead,
    refusals,
)
from app.services import actor, memory_history
from app.services.filesystem import (
    EPISODE_META,
    get_room_dir,
    parse_memory,
    parse_timestamp,
    read_memory_file,
    room_exists,
    unmanaged_meta,
)

router = APIRouter(prefix="/rooms/{room_name}/memory-history", tags=["memory"])


def _require_room(room_name: str) -> None:
    if not room_exists(room_name):
        raise HTTPException(status_code=404, detail="Room not found")


def _version_of(room_name: str, key: str, version: int) -> tuple[dict, str] | None:
    """``key`` at ``version``: the file when it is the current one, else its retained copy."""
    room_dir = get_room_dir(room_name)
    current = read_memory_file(room_dir, key)
    if current and current[0].get("version", 1) == version:
        return current
    entry = memory_history.find(room_dir, key, version)
    if entry is None:
        return None
    return parse_memory(memory_history.text_of(room_dir, entry))


def _no_version(room_name: str, key: str, version: int) -> HTTPException:
    return HTTPException(
        status_code=404, detail=f"No version {version} of '{key}' in room '{room_name}'"
    )


@router.get("", response_model=MemoryHistoryRead, responses=refusals(404))
async def get_history(
    room_name: str,
    key: str = Query(..., description="The memory's key"),
):
    """A memory's versions, oldest first: who wrote each, when, and its size."""
    _require_room(room_name)
    room_dir = get_room_dir(room_name)
    versions = [
        MemoryVersionRead(
            version=e.version,
            by=e.by,
            at=parse_timestamp(e.at),
            state="deleted" if e.event == memory_history.DELETED else "replaced",
            ended_by=e.replaced_by,
            ended_at=parse_timestamp(e.replaced_at),
            bytes=e.bytes,
            lines=e.lines,
        )
        for e in memory_history.entries(room_dir, key)
    ]
    current = read_memory_file(room_dir, key)
    current_version = None
    if current:
        meta, body = current
        current_version = meta.get("version", 1)
        size, lines = memory_history.body_size(body)
        versions.append(
            MemoryVersionRead(
                version=current_version,
                by=meta.get("updated_by") or meta.get("created_by"),
                at=parse_timestamp(meta.get("updated_at") or meta.get("created_at")),
                state="current",
                bytes=size,
                lines=lines,
            )
        )
    if not versions:
        raise HTTPException(status_code=404, detail=f"No memory '{key}' in room '{room_name}'")
    return MemoryHistoryRead(key=key, current_version=current_version, versions=versions)


@router.get("/version", response_model=MemoryRead, responses=refusals(404))
async def get_version(
    room_name: str,
    key: str = Query(..., description="The memory's key"),
    version: int = Query(..., ge=1, description="Which version"),
):
    """One version of a memory, read the way ``GET /memory/{key}`` reads the current one."""
    _require_room(room_name)
    found = _version_of(room_name, key, version)
    if found is None:
        raise _no_version(room_name, key, version)
    meta, body = found
    return _memory_read_from_file(room_name, key, meta, body)


@router.post("/restore", response_model=MemoryRead, responses=refusals(403, 404, 409, 422))
async def restore_version(room_name: str, payload: MemoryRestore, request: Request):
    """Write a version's text back as the memory's newest version.

    History is never rewritten: the version being replaced is retained like
    any other. A memory that was deleted comes back with the frontmatter and
    thread it had; one that exists has its own left as is, and only its text
    changes.
    """
    _require_room(room_name)
    created_by = actor.bind_delegated_actor(
        request, room_name, payload.created_by, field="created_by"
    )
    room_dir = get_room_dir(room_name)
    current = read_memory_file(room_dir, payload.key)
    if current and current[0].get("version", 1) == payload.version:
        raise HTTPException(
            status_code=409,
            detail=f"Version {payload.version} is already the current version of '{payload.key}'",
        )
    found = _version_of(room_name, payload.key, payload.version)
    if found is None:
        raise _no_version(room_name, payload.key, payload.version)
    meta, body = found
    value = _reconstruct_value(meta, body)
    _guard_manifest(request, room_name, payload.key, value)
    item = MemoryCreate(
        key=payload.key,
        value=value,
        created_by=created_by,
        meta=None if current else unmanaged_meta(meta) or None,
    )
    episode = meta.get(EPISODE_META)
    system = {EPISODE_META: episode} if episode and not current else None
    [restored] = await upsert_memories(
        room_name, MemoryBatchCreate(items=[item]), people=True, system=system
    )
    return restored
