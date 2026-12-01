# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Memory API — persistent namespaced key-value store with semantic search.

Backed by markdown files (canonical) plus a local JSONL embedding index — no
database.

POST   /rooms/{room}/memory              — create/upsert memories (batch support)
GET    /rooms/{room}/memory              — list memories (prefix filter, pagination)
GET    /rooms/{room}/memory/summaries    — the same list with titles, without text
GET    /rooms/{room}/memory/{key:path}   — get a specific memory by key
DELETE /rooms/{room}/memory/{key:path}   — delete a memory
POST   /rooms/{room}/memory/search       — semantic vector search
POST   /rooms/{room}/memory/subscribe    — subscribe to key pattern changes
DELETE /rooms/{room}/memory/subscribe/{id} — unsubscribe
GET    /rooms/{room}/memory/subscriptions — list active subscriptions
"""

import asyncio
import fnmatch
import hashlib
import json
import logging
import re
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from app.bus import agent_channel, bus, room_channel
from app.schemas import (
    MemoryBatchCreate,
    MemoryRead,
    MemorySearchRequest,
    MemorySearchResponse,
    MemorySearchResult,
    MemorySummaryRead,
    SubscriptionCreate,
    SubscriptionRead,
    ThreadRepliesRead,
    refusals,
)
from app.services import (
    actor,
    hold_sweep,
    in_memory_store,
    knowledge,
    links,
    memory_history,
    memory_kinds,
    memory_sync,
    principals,
    room_settings,
    search_index,
    subagents,
    uploads,
)
from app.services.embedding import embed_text
from app.services.filesystem import (
    EPISODE_META,
    MANAGED_META,
    SYSTEM_META,
    UPLOAD_META,
    delete_memory_file,
    get_room_dir,
    list_memory_files,
    parse_timestamp,
    read_memory_file,
    recover_timestamps,
    room_exists,
    system_meta,
    unmanaged_meta,
    value_to_content,
    write_memory_file,
)
from app.services.search_index import stable_memory_id
from app.services.tasks import is_board_row, mint_episode_urn

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/rooms/{room_name}/memory", tags=["memory"])


def _require_room(room_name: str) -> None:
    if not room_exists(room_name):
        raise HTTPException(status_code=404, detail="Room not found")


def _not_found(room_name: str, key: str) -> str:
    """A 404 that says what was missing, so a caller printing it can act on it."""
    return f"No memory '{key}' in room '{room_name}'"


def _flatten_value(value: dict | str) -> str:
    """Convert a memory value to flat text for embedding."""
    if isinstance(value, str):
        return value
    return json.dumps(value, indent=2, default=str)


def _is_agent_manifest(key: str) -> bool:
    """``agents/<handle>`` itself, not one of its sub-keys like ``/notes``."""
    handle = key.removeprefix("agents/")
    return handle != key and bool(handle) and "/" not in handle


def _manifest_adapter(value: dict, content_text: str) -> str | None:
    """The adapter a manifest names, from a structured value or its YAML text."""
    adapter = value.get("adapter")
    if isinstance(adapter, str):
        return adapter
    try:
        import yaml

        parsed = yaml.safe_load(value.get("text", content_text)) or {}
    except Exception:
        return None
    found = parsed.get("adapter") if isinstance(parsed, dict) else None
    return found if isinstance(found, str) else None


def _reconstruct_value(meta: dict, content: str) -> dict | str:
    """Rebuild the API ``value`` from a memory file.

    Structured values (dicts with keys beyond ``text``) are round-tripped via
    the ``value`` frontmatter key written at ``create`` time; pure-text values
    are reconstructed from the markdown body.
    """
    if "value" in meta and meta["value"] is not None:
        return meta["value"]
    return {"text": content} if content else {}


def _memory_read_from_file(room_name: str, key: str, meta: dict, content: str) -> MemoryRead:
    """Build a MemoryRead from a memory file's frontmatter + body.

    Stamps come from :func:`recover_timestamps`, which falls back to the file's
    mtime rather than to read time — a memory whose frontmatter lost its
    ``updated_at`` would otherwise report a different, always-newest timestamp on
    every read and drift to the end of any time-ordered view.
    """
    created_at, updated_at = recover_timestamps(meta, get_room_dir(room_name) / f"{key}.md")
    return MemoryRead(
        id=stable_memory_id(room_name, key),
        room_name=room_name,
        key=key,
        value=_reconstruct_value(meta, content),
        content_text=content or None,
        created_by=meta.get("created_by", "unknown"),
        updated_by=meta.get("updated_by"),
        version=meta.get("version", 1),
        tags=meta.get("tags"),
        meta=unmanaged_meta(meta) or None,
        episode=meta.get(EPISODE_META),
        expandable=links.is_expandable(meta),
        created_at=created_at,
        updated_at=updated_at,
        file_path=f"rooms/{room_name}/{key}.md",
    )


def _memory_summary_from_file(
    room_name: str, key: str, meta: dict, content: str
) -> MemorySummaryRead:
    """A memory's list entry: its title and frontmatter, without its text."""
    created_at, updated_at = recover_timestamps(meta, get_room_dir(room_name) / f"{key}.md")
    value = _reconstruct_value(meta, content)
    return MemorySummaryRead(
        key=key,
        title=memory_title(key, value, content),
        structured=isinstance(value, list) or (isinstance(value, dict) and "text" not in value),
        created_by=meta.get("created_by", "unknown"),
        updated_by=meta.get("updated_by"),
        version=meta.get("version", 1),
        tags=meta.get("tags"),
        meta=unmanaged_meta(meta) or None,
        episode=meta.get(EPISODE_META),
        expandable=links.is_expandable(meta),
        created_at=created_at,
        updated_at=updated_at,
    )


#: How long a title is at most, the app's ``firstLine`` cap.
TITLE_CHARS = 120


def memory_title(key: str, value: Any, content: str | None) -> str:
    """What a memory is called: a structured value's ``title``, else the first
    line of its text, else its key. The app's ``memoryTitle``
    (``lib/memory-preview.ts``) says the same, so a list and an opened memory
    never disagree."""
    if isinstance(value, dict):
        title = value.get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
    if isinstance(value, str):
        body = value
    elif isinstance(value, dict) and isinstance(value.get("text"), str):
        body = value["text"]
    else:
        body = content or key
    line = next(
        (ln.strip() for ln in body.split("\n") if ln.strip() and not ln.strip().startswith("---")),
        "",
    )
    return re.sub(r"^#+\s*", "", line)[:TITLE_CHARS] or key


def _notify_change(room_name: str, key: str, updated_by: str, version: int) -> None:
    """Publish a memory-change event to the room channel and matching subscribers."""
    payload = {
        "type": "memory_changed",
        "room_name": room_name,
        "key": key,
        "version": version,
        "updated_by": updated_by,
        "created_at": datetime.now(UTC).isoformat(),
    }
    bus.publish(room_channel(room_name), payload)
    for sub in in_memory_store.list_subscriptions(room_name):
        if fnmatch.fnmatch(key, sub.key_pattern):
            bus.publish(agent_channel(sub.subscriber), payload)


# Strong refs for the fire-and-forget broadcasts below — an unreferenced
# asyncio task can be garbage-collected mid-flight (mirrors
# RoomChannelManager._tasks / PlanSyncEngine._tasks).
_broadcast_tasks: set[asyncio.Task[Any]] = set()


def _broadcast_memory_write(
    room_name: str,
    *,
    key: str,
    content: str,
    version: int,
    base_version: int | None,
    created_by: str,
    updated_by: str,
    updated_at: str,
    tags: list[str] | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """Schedule an ``extraction`` knowledge push mirroring a direct memory write.

    Fire-and-forget: the write has already landed on disk and in the index, so a
    broadcast failure must never surface as a write failure. A room with no live
    channel is a silent no-op, same as the plan-sync consumer.
    """
    from app.services import room_channels

    managed = room_channels.manager.get(room_name)
    if managed is None:
        return
    write = memory_sync.KnowledgeWrite(
        key=key,
        content=content,
        version=version,
        base_version=base_version,
        created_by=created_by,
        updated_by=updated_by,
        updated_at=updated_at,
        tags=tags,
        meta=meta,
    )
    recipients = room_channels.manager.members(room_name)
    task = asyncio.create_task(_send_memory_write_knowledge(room_name, managed, write, recipients))
    _broadcast_tasks.add(task)
    task.add_done_callback(_broadcast_tasks.discard)


async def _send_memory_write_knowledge(
    room_name: str, managed: Any, write: memory_sync.KnowledgeWrite, recipients: list[str]
) -> None:
    """Broadcast ``write`` on the room channel and record it locally.

    ``ingest_local`` makes the transcript/UI bus see it even if SLIM never loops
    the broadcast back; it only records, so it cannot re-enter this write path.
    """
    from app.services.message_slim import serialize_content

    envelope = memory_sync.build_knowledge_envelope(
        room=room_name,
        write=write,
        recipients=recipients,
        subkind=memory_sync.MEMORY_WRITE_SUBKIND,
    )
    content = serialize_content(envelope, extra={"content": f"memory updated → {write.key}"})
    try:
        await managed.channel.send(envelope, extra={"content": content["content"]})
    except Exception:
        logger.warning("failed to broadcast memory-write knowledge on room %s", room_name)
    if managed.persister is not None:
        managed.persister.ingest_local(envelope, content)


@router.post(
    "",
    response_model=list[MemoryRead],
    status_code=201,
    responses=refusals(400, 403, 404, 409, 422),
)
async def create_memories(room_name: str, payload: MemoryBatchCreate, request: Request):
    """Create or upsert one or more memories (batch: 1-100 items).

    Writes markdown files to ``.mycelium/rooms/{room_name}/`` and updates the
    JSONL search index. Conflict policy: last-write-wins ordered by the memory's
    incrementing ``version``; a write against a stale ``base_version`` is
    rejected with the current content + who/when last wrote it.
    """
    # An agent's owner (or a handle it allows) may author as the agent, as it
    # may reply and post as it: a runner-started agent writes memory as itself.
    for item in payload.items:
        item.created_by = actor.bind_delegated_actor(
            request, room_name, item.created_by, field="created_by"
        )
        if _is_agent_manifest(item.key) and subagents.SEPARATOR in item.key:
            # A colon is a subagent's alone, recorded with its parent: no agent
            # is named like one.
            raise HTTPException(
                status_code=422,
                detail=f"An agent's handle can't have a colon: {item.key}. "
                "A subagent is started with `mycelium subagent start <name>`.",
            )
        _guard_manifest(request, room_name, item.key, item.value)
    return await upsert_memories(room_name, payload, people=True)


def _guard_manifest(
    request: Request, room_name: str, key: str, value: Any, *, deleting: bool = False
) -> None:
    """Refuse a write that changes who may act as an agent, unless the caller may.

    Only with a verified caller: with sign-in off, anyone can claim any handle
    anyway, so there is nothing for this to protect.
    """
    if not _is_agent_manifest(key):
        return
    principal = actor.current_principal(request)
    if principal is None:
        return
    content = "" if deleting else value_to_content(value)
    refusal = principals.grant_change_refusal(
        room_name, key.removeprefix("agents/"), content, principal.handle, deleting=deleting
    )
    if refusal:
        raise HTTPException(
            status_code=memory_kinds.CODES["memory.not_owner"],
            detail={"error": "memory.not_owner", "message": refusal, "key": key},
        )


async def upsert_memories(
    room_name: str,
    payload: MemoryBatchCreate,
    *,
    notify: bool = True,
    system: dict[str, Any] | None = None,
    people: bool = False,
    keep_version: bool = False,
) -> list[MemoryRead]:
    """The write itself, with ``created_by`` already resolved to its true author.

    Split from the route so backend-owned writers (the synthesizer, an engine
    manifest) reuse the one correct upsert without routing their actor through a
    request body they never had.

    ``notify=False`` is for writes that are not news — a assignment heartbeat
    re-dating a lease it already holds.  The file, the index and the link graph
    are all updated exactly as usual; what is skipped is telling the room, which
    a loop running every few seconds must not do.

    ``system`` sets the store-owned frontmatter in :data:`SYSTEM_META`: the
    ``episode`` a task is bound to, and the ``upload`` an uploads/ record names.  An in-process parameter has
    no wire form, so nothing over HTTP can point a row at a thread it was never
    part of; the same key stays ignored in ``MemoryCreate.meta``.

    It is **write-once**: a value already on the row wins, so a task stays bound
    to the thread its history is in for the row's whole life.

    ``people`` is a write from the memory route (the app's editor, ``memory
    set``, an agent): each item is checked against its kind
    (``services/memory_kinds.py``) before any is saved, so a refused batch
    saves nothing. The hub's own writers leave it off: they own what a kind
    keeps from people (a run's record, a lease's claim fields).

    ``keep_version`` leaves the version as it is, for a write that only
    re-dates a lease: an editor open on the row isn't told it was edited.
    """
    _require_room(room_name)
    if system and not set(system) <= SYSTEM_META:
        raise ValueError(
            f"system meta outside {sorted(SYSTEM_META)}: {sorted(set(system) - SYSTEM_META)}"
        )
    room_dir = get_room_dir(room_name)

    from app.services.metrics import record_memory_write

    # Every item is checked before any is saved, so a refused batch saves
    # nothing: its kind (from the memory route), a room setting's value, and
    # the version it was written over.
    drawn: dict[int, str] = {}
    setting_values: dict[int, Any] = {}
    for i, item in enumerate(payload.items):
        value = item.value if isinstance(item.value, dict) else {"text": item.value}
        existing = read_memory_file(room_dir, item.key)
        existing_meta = existing[0] if existing else {}
        current_version = existing_meta.get("version", 0) if existing else 0

        if people:
            try:
                redrawn = memory_kinds.check(item.key, value_to_content(value), item.meta, existing)
            except memory_kinds.Refused as e:
                raise HTTPException(status_code=e.status, detail=e.detail(item.key)) from e
            if redrawn is not None:
                drawn[i] = redrawn
            # What a memory says it is as knowledge: its kind, its task and
            # what it came from (``services/knowledge.py``).
            try:
                item.meta = knowledge.check(room_name, item.key, item.meta or {}, existing_meta)
            except knowledge.Refused as e:
                raise HTTPException(
                    status_code=memory_kinds.CODES[e.code],
                    detail={"error": e.code, "message": e.message, "key": item.key},
                ) from e

        # A room setting is checked against the room settings table here, at the
        # one write path, so every writer gets the same refusal.
        if room_settings.is_setting_key(item.key):
            try:
                setting_values[i] = room_settings.check_write(item.key, item.meta, existing_meta)
            except room_settings.RoomSettingError as exc:
                unknown = isinstance(exc, room_settings.UnknownSetting)
                code = "memory.setting_unknown" if unknown else "memory.setting_invalid"
                raise HTTPException(
                    status_code=memory_kinds.CODES[code],
                    detail={"error": code, "message": str(exc), "key": item.key},
                ) from exc

        # Conflict check: a supplied base_version must match what's on disk.
        if item.base_version is not None and item.base_version != current_version:
            raise HTTPException(
                status_code=memory_kinds.CODES["memory.stale_base"],
                detail={
                    "error": "memory.stale_base",
                    "message": (
                        f"Write for '{item.key}' expected version {item.base_version} "
                        f"but current version is {current_version}"
                    ),
                    "key": item.key,
                    "current_version": current_version,
                    "current_content": existing[1] if existing else None,
                    "updated_by": existing_meta.get("updated_by")
                    or existing_meta.get("created_by"),
                    "updated_at": existing_meta.get("updated_at"),
                },
            )

    results: list[MemoryRead] = []
    write_metrics: list[bool] = []
    for i, item in enumerate(payload.items):
        value = item.value if isinstance(item.value, dict) else {"text": item.value}
        content_text = item.content_text or _flatten_value(item.value)
        if i in drawn:
            # A body drawn from its field (a summary, a decision): the field
            # this write changed is the source, so the text follows it.
            value = {"text": drawn[i]}
            content_text = drawn[i]
        body = value_to_content(value)

        existing = read_memory_file(room_dir, item.key)
        existing_meta = existing[0] if existing else {}
        current_version = existing_meta.get("version", 0) if existing else 0
        setting_value = setting_values.get(i)

        now = datetime.now(UTC)
        # A write that names no tags keeps the ones the memory has, like the rest
        # of its frontmatter; an empty list clears them.
        tags = item.tags if item.tags is not None else existing_meta.get("tags")
        if existing:
            new_version = current_version if keep_version else current_version + 1
            created_by = existing_meta.get("created_by", item.created_by)
            created_at = parse_timestamp(existing_meta.get("created_at")) or now
        else:
            # A key that was deleted carries on from its last version, so
            # each version number names one text in its history.
            new_version = memory_history.last_version(room_dir, item.key) + 1
            created_by = item.created_by
            created_at = now

        # Frontmatter the store doesn't manage is user data — carry it forward so
        # a content update doesn't silently drop a page's `expandable: true` or
        # its typed relations — then overlay whatever this write supplies.
        extra_meta: dict[str, Any] = unmanaged_meta(existing_meta)
        if item.meta:
            extra_meta.update({k: v for k, v in item.meta.items() if k not in MANAGED_META})
        if room_settings.is_setting_key(item.key):
            extra_meta[room_settings.VALUE_FIELD] = setting_value

        # The store's own minted keys, which nothing here recomputes. ``system``
        # supplies one; what the row already carries wins, so the binding is
        # write-once: a field write cannot silently unbind a row from its thread,
        # and a later writer cannot move it onto a different one.
        if system:
            extra_meta.update(system)
        extra_meta.update(system_meta(existing_meta))

        # Every memory can be discussed, whatever its namespace and whoever
        # wrote it — a task, a `context/` note, a `skills/` doc, an `agents/`
        # manifest — so each carries a thread from the moment it exists rather
        # than only once someone wants to argue about it. Ungated on purpose: a
        # namespace with no chat and nothing saying why reads as a bug, so
        # `is_board_row` below stays the only line — everything is *discussed*,
        # the board namespaces are *worked*. The merge above is write-once (an
        # existing binding won), so this fires only on creation and each memory
        # gets a distinct URN.
        if EPISODE_META not in extra_meta:
            extra_meta[EPISODE_META] = mint_episode_urn(room_name)

        # Persist structured values into frontmatter so non-text keys survive
        # the round-trip (the markdown body only carries the ``text``/rendering).
        structured = set(value.keys()) != {"text"}
        if structured:
            extra_meta["value"] = value

        write_memory_file(
            room_dir,
            item.key,
            body,
            created_by=created_by,
            updated_by=item.created_by,
            version=new_version,
            tags=tags,
            created_at=created_at,
            updated_at=now,
            extra_meta=extra_meta or None,
        )

        embedding = None
        if item.embed:
            embedding = await asyncio.to_thread(embed_text, content_text)
        else:
            # A metadata-only write (a claim, a renewal) leaves the prose alone,
            # so it must leave the vector alone too. The index record is replaced
            # wholesale, so not carrying the old embedding forward would quietly
            # drop the memory out of semantic search.
            embedding = search_index.embedding_for(room_name, item.key)
        write_metrics.append(item.embed)

        search_index.upsert(
            room_name,
            {
                "key": item.key,
                "room_name": room_name,
                "content_text": content_text,
                "embedding": embedding,
                "value": value if structured else None,
                "created_by": created_by,
                "updated_by": item.created_by,
                "version": new_version,
                "tags": tags,
                "meta": unmanaged_meta(extra_meta) or None,
                "episode": extra_meta.get(EPISODE_META),
                "expandable": links.is_expandable(extra_meta),
                "created_at": created_at.isoformat(),
                "updated_at": now.isoformat(),
                "file_path": f"rooms/{room_name}/{item.key}.md",
            },
        )
        links.upsert(room_name, item.key, extra_meta, body)

        results.append(
            MemoryRead(
                id=stable_memory_id(room_name, item.key),
                room_name=room_name,
                key=item.key,
                value=value,
                content_text=content_text,
                created_by=created_by,
                updated_by=item.created_by,
                version=new_version,
                tags=tags,
                meta=unmanaged_meta(extra_meta) or None,
                episode=extra_meta.get(EPISODE_META),
                expandable=links.is_expandable(extra_meta),
                created_at=created_at,
                updated_at=now,
                file_path=f"rooms/{room_name}/{item.key}.md",
            )
        )
        if not notify:
            continue
        _notify_change(room_name, item.key, item.created_by, new_version)
        _broadcast_memory_write(
            room_name,
            key=item.key,
            content=body.rstrip("\n") + "\n",
            version=new_version,
            base_version=current_version if existing else None,
            created_by=created_by,
            updated_by=item.created_by,
            updated_at=now.isoformat(),
            # The whole of both, empty included, so a field this write cleared
            # is cleared on every copy too.
            tags=list(tags) if isinstance(tags, list) else [],
            meta=unmanaged_meta(extra_meta),
        )
        # A board row appearing for the first time is the room filing work: raise
        # a `filed` notice into the timeline, naming the task, its kind (so it
        # reads "New decision" not always "New task") and who it is for. Only on
        # creation — a later write is a state change, carried by its own verb.
        # Board namespaces only, deliberately: a threaded `context/` note is
        # something to discuss, and announcing it as filed work would put it on a
        # timeline that reads as the board.
        if not existing and is_board_row(item.key):
            from app.services.room_channels import manager

            first_line = next((ln for ln in content_text.splitlines() if ln.strip()), item.key)
            await manager.raise_notice(
                room_name,
                subkind="filed",
                key=item.key,
                title=first_line.lstrip("# ").strip(),
                episode=extra_meta.get(EPISODE_META),
                by=str(created_by).lstrip("@"),
                kind=extra_meta.get("kind"),
                **({"for": str(extra_meta["assignee"])} if extra_meta.get("assignee") else {}),
            )
        # Usage: an agent's manifest appearing is an agent joining the room.
        # Counted by its adapter kind only, never its handle.
        if not existing and _is_agent_manifest(item.key):
            from app.services import analytics as usage

            await asyncio.to_thread(usage.agent_joined, _manifest_adapter(value, content_text))

    for embedded in write_metrics:
        record_memory_write(scope="namespace", embedded=embedded)

    return results


# The model is for the docs and the generated client: the handler answers with
# its own Response (for the ETag and the 304), which FastAPI passes through.
@router.get("", response_model=list[MemoryRead], responses=refusals(404))
async def list_memories(
    room_name: str,
    request: Request,
    prefix: str | None = Query(None, description="Key prefix filter"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """List memories in a room (from the filesystem).

    Supports ETag / If-None-Match for efficient sync — returns 304 if nothing
    changed.
    """
    return _listed(room_name, request, prefix, limit, offset, _memory_read_from_file)


@router.get("/summaries", response_model=list[MemorySummaryRead], responses=refusals(404))
async def list_memory_summaries(
    room_name: str,
    request: Request,
    prefix: str | None = Query(None, description="Key prefix filter"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
):
    """List memories in a room as a list shows them: titles and frontmatter, no text.

    Paged and cached like the full list, newest first. A memory's text is
    read one memory at a time (``GET /memory/{key}``). A thread started from a
    message also says what has been said in it (``thread``), so the cache
    stamp follows the room's history as well as its memories.
    """
    from app.services import threads
    from app.services.persister import TRANSCRIPT_FILENAME, _stat_stamp

    said: dict[str, dict[str, Any]] | None = None

    def build(room: str, key: str, meta: dict, content: str) -> MemorySummaryRead:
        nonlocal said
        summary = _memory_summary_from_file(room, key, meta, content)
        if threads.is_message_thread(key) and summary.episode:
            # One pass over the history for the page, and only for a page holding one.
            if said is None:
                said = threads.replies(room)
            summary.thread = ThreadRepliesRead(**said.get(summary.episode, {}))
        return summary

    # Checked before the history is stamped: looking a room's folder up makes it.
    _require_room(room_name)
    history = _stat_stamp(get_room_dir(room_name) / TRANSCRIPT_FILENAME)
    return _listed(room_name, request, prefix, limit, offset, build, salt=str(history))


def _listed(
    room_name: str,
    request: Request,
    prefix: str | None,
    limit: int,
    offset: int,
    build: Any,
    *,
    salt: str = "",
) -> Response:
    """A page of a room's memories, newest first, each made by ``build``, with
    an ETag (from the newest write, and ``salt``) so a caller that has it
    already gets a 304."""
    _require_room(room_name)
    room_dir = get_room_dir(room_name)
    file_entries = list_memory_files(room_dir, prefix=prefix, limit=limit + offset)

    latest_ts = max((str(meta.get("updated_at", "")) for _, meta, _ in file_entries), default="")
    stamp = f"{latest_ts}{salt}"
    etag = '"' + hashlib.md5(stamp.encode()).hexdigest() + '"' if latest_ts else '"empty"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})

    page = file_entries[offset : offset + limit]
    memories = [build(room_name, key, meta, content) for key, meta, content in page]

    from fastapi.encoders import jsonable_encoder

    return Response(
        content=json.dumps(jsonable_encoder(memories)),
        media_type="application/json",
        headers={"ETag": etag},
    )


# ── Search & Subscriptions (must be BEFORE {key:path} catch-all) ──────────


@router.post("/search", response_model=MemorySearchResponse, responses=refusals(404))
async def search_memories(room_name: str, payload: MemorySearchRequest):
    """Semantic vector search over memories in a room.

    Brute-force cosine over the room's local JSONL index.
    """
    from app.services.metrics import record_memory_search

    t0 = time.monotonic()
    _require_room(room_name)

    query_embedding = await asyncio.to_thread(embed_text, payload.query)
    hits = search_index.search(
        room_name,
        query_embedding,
        limit=payload.limit,
        min_similarity=payload.min_similarity,
    )

    room_dir = get_room_dir(room_name)
    results = []
    for rec, similarity in hits:
        value = rec.get("value")
        if value is None:
            value = {"text": rec.get("content_text")} if rec.get("content_text") else {}
        # An index record predating a stamp resolves against the file it points
        # at, never against read time (see _memory_read_from_file).
        created_at, updated_at = recover_timestamps(rec, room_dir / f"{rec['key']}.md")
        memory_read = MemoryRead(
            id=stable_memory_id(room_name, rec["key"]),
            room_name=room_name,
            key=rec["key"],
            value=value,
            content_text=rec.get("content_text"),
            created_by=rec.get("created_by", "unknown"),
            updated_by=rec.get("updated_by"),
            version=rec.get("version", 1),
            tags=rec.get("tags"),
            meta=rec.get("meta") or None,
            episode=rec.get(EPISODE_META),
            expandable=bool(rec.get("expandable")),
            created_at=created_at,
            updated_at=updated_at,
            file_path=rec.get("file_path"),
        )
        results.append(MemorySearchResult(memory=memory_read, similarity=similarity))

    record_memory_search(
        duration_ms=(time.monotonic() - t0) * 1000,
        results_returned=len(results),
    )
    return MemorySearchResponse(results=results, total=len(results))


@router.post(
    "/subscribe", response_model=SubscriptionRead, status_code=201, responses=refusals(404)
)
async def subscribe(room_name: str, payload: SubscriptionCreate):
    """Subscribe to memory change notifications for a key pattern."""
    _require_room(room_name)
    sub = in_memory_store.StoredSubscription(
        room_name=room_name,
        subscriber=payload.subscriber,
        key_pattern=payload.key_pattern,
    )
    in_memory_store.add_subscription(sub)
    return SubscriptionRead.model_validate(sub)


@router.delete("/subscribe/{subscription_id}", status_code=204, responses=refusals(404))
async def unsubscribe(room_name: str, subscription_id: UUID):
    """Remove a memory subscription."""
    if not in_memory_store.remove_subscription(room_name, subscription_id):
        raise HTTPException(status_code=404, detail="Subscription not found")


@router.get("/subscriptions", response_model=list[SubscriptionRead])
async def list_subscriptions(room_name: str):
    """List active memory subscriptions for a room."""
    return [
        SubscriptionRead.model_validate(s) for s in in_memory_store.list_subscriptions(room_name)
    ]


# ── Key-path routes (catch-all, must be LAST) ─────────────────────────────


@router.get("/{key:path}", response_model=MemoryRead, responses=refusals(404))
async def get_memory(room_name: str, key: str):
    """Get a specific memory by key (from the filesystem)."""
    _require_room(room_name)
    room_dir = get_room_dir(room_name)
    file_data = read_memory_file(room_dir, key)
    if not file_data:
        raise HTTPException(status_code=404, detail=_not_found(room_name, key))
    meta, content = file_data
    return _memory_read_from_file(room_name, key, meta, content)


@router.delete("/{key:path}", status_code=204, responses=refusals(400, 403, 404, 409, 422))
async def delete_memory(
    room_name: str,
    key: str,
    request: Request,
    by: str | None = Query(None, description="Who is deleting it, for the memory's history"),
):
    """Delete a memory by key. Removes the file and its search-index entry.

    Its last version is retained in the room's history, so ``POST
    /rooms/{room}/memory-history/restore`` can bring it back. An ``uploads/`` record
    takes its file's bytes with it once no other upload in the room names
    them. An agent's manifest is its owner's to remove.
    """
    _guard_manifest(request, room_name, key, None, deleting=True)
    await remove_memory(room_name, key, by=actor.bind_optional_actor(request, by, field="by"))


async def remove_memory(room_name: str, key: str, *, by: str | None = None) -> None:
    """The delete itself, for the route and for the hub's own removals (an
    agent leaving, a rename), which are authorized where they start."""
    room_dir = get_room_dir(room_name)
    found = read_memory_file(room_dir, key)
    file_deleted = delete_memory_file(room_dir, key, by=by)
    index_deleted = search_index.remove(room_name, key)
    links.remove(room_name, key)
    if not file_deleted and not index_deleted:
        raise HTTPException(status_code=404, detail=_not_found(room_name, key))
    upload = found[0].get(UPLOAD_META) if found else None
    if isinstance(upload, dict):
        uploads.forget_blob(room_name, upload.get("sha256"))
    # Deleting an agent's manifest removes it from the room, so the rows it
    # held go back to the pool.
    if file_deleted and _is_agent_manifest(key):
        await hold_sweep.holder_removed(room_name, key.removeprefix("agents/"))
