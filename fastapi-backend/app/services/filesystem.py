# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Memory storage — markdown files with YAML frontmatter.

File format:
    ---
    key: decisions/db
    created_by: agent-a
    updated_by: agent-b
    version: 2
    tags: [backend, database]
    created_at: 2026-03-22T10:00:00Z
    updated_at: 2026-03-22T11:00:00Z
    ---
    PostgreSQL chosen for graph+SQL+vector support.
"""

import contextlib
import copy
import json
import logging
import re
import threading
import time
import uuid
import zlib
from collections import OrderedDict
from datetime import UTC, datetime
from pathlib import Path, PurePath
from typing import Any

import yaml

from app.services import memory_history

logger = logging.getLogger(__name__)

# Room metadata sidecar. Rooms are folders; this file holds room attributes
# (description, visibility, creation time) not derivable from memory files.
# read_room_meta synthesizes defaults when the sidecar is missing.
ROOM_META_FILENAME = ".room.json"

# Sentinel for "no default" so we can distinguish None from missing
_MISSING = object()

# Last-resort stamp for a memory with no recoverable time (see recover_timestamps).
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# The frontmatter key binding a task to its thread: the episode URN of
# the coordination that happens inside the row. Minted by the backend, never by a
# caller — a row that could be pointed at someone else's thread by a field write
# would be a board row claiming a conversation it was never part of.
EPISODE_META = "episode"

# The frontmatter key binding an ``uploads/`` memory to the file it records:
# its blob's hash, size, type and original name (``services/uploads.py``).
# Store-owned like the episode, so a memory write can't point a record at
# another blob or change the type a file is served as.
UPLOAD_META = "upload"

# Frontmatter the store owns. Everything else in a memory's frontmatter is user
# data: it survives a rewrite, a caller can set it via ``MemoryCreate.meta``, and
# it is returned as ``MemoryRead.meta``.
MANAGED_META = frozenset(
    {
        "key",
        "created_by",
        "updated_by",
        "version",
        "created_at",
        "updated_at",
        "tags",
        "value",
        EPISODE_META,
        UPLOAD_META,
    }
)

# The managed keys the write path does not recompute: minted once and carried
# forward verbatim on every later write. Managed, so no caller sets one through
# ``MemoryCreate.meta``; carried forward, so a write that doesn't supply one
# keeps what the row has instead of dropping it.
SYSTEM_META = frozenset({EPISODE_META, UPLOAD_META})


def unmanaged_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """The user-owned half of a memory's frontmatter — everything outside MANAGED_META."""
    return {k: v for k, v in meta.items() if k not in MANAGED_META}


def system_meta(meta: dict[str, Any]) -> dict[str, Any]:
    """The system-minted half of a memory's frontmatter, for carrying forward.

    Empty values are dropped rather than carried: a row whose ``episode`` was
    hand-blanked in the file reads as unbound, not as bound to "".
    """
    return {k: v for k, v in meta.items() if k in SYSTEM_META and v not in (None, "")}


def get_data_dir() -> Path:
    """Get the .mycelium data directory, creating it if needed."""
    from app.config import settings

    data_dir = Path(settings.MYCELIUM_DATA_DIR)
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


#: A random id written once into the data dir, so two hubs (or a hub and a
#: client) can tell whether they share a store whatever path each sees it at.
#: The CLI reads and writes the same file (``mycelium/hubs.py``).
STORE_ID_FILE = ".store-id"


def store_id() -> str:
    """This store's id, written on first use."""
    path = get_data_dir() / STORE_ID_FILE
    with contextlib.suppress(FileNotFoundError):
        if found := path.read_text().strip():
            return found
    new = uuid.uuid4().hex
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(new + "\n")
    except FileExistsError:
        return path.read_text().strip() or new
    return new


class UnsafePathError(ValueError):
    """A client-supplied room name or memory key would resolve outside its directory."""


def contained(base_dir: Path, relative: str) -> Path:
    """``base_dir / relative``, refusing a result that resolves outside ``base_dir``.

    Rejects ``..`` segments, absolute paths, symlinks that leave the base, and the
    base itself. The returned path is unresolved, so callers keep their existing
    path semantics. Also rejects a backslash, which Windows reads as a separator
    (so ``a\\b`` and ``a/b`` would be one file), and an empty segment.
    """
    if "\\" in relative or any(not part.strip() for part in relative.split("/")):
        raise UnsafePathError(f"not a valid name: {relative!r}")
    path = base_dir / relative
    resolved, base = path.resolve(), base_dir.resolve()
    if resolved == base or not resolved.is_relative_to(base):
        raise UnsafePathError(f"path escapes {base_dir.name}/: {relative!r}")
    return path


def room_path(room_name: str) -> Path:
    """A room's directory path, not created. Raises ``UnsafePathError`` on an escaping name."""
    return contained(get_data_dir() / "rooms", room_name)


def get_room_dir(room_name: str) -> Path:
    """Get the directory for a room, creating it if needed."""
    room_dir = room_path(room_name)
    room_dir.mkdir(parents=True, exist_ok=True)
    return room_dir


def get_users_dir() -> Path:
    """Get the global users store directory, creating it if needed.

    People span rooms, so the user store is global (a sibling of ``rooms/``)
    rather than room-scoped like ``agents/``. Records are the same
    markdown+frontmatter format as any memory, at ``users/<handle>.md``.
    """
    users_dir = get_data_dir() / "users"
    users_dir.mkdir(parents=True, exist_ok=True)
    return users_dir


def _sanitize_filename(key: str) -> str:
    """Convert a memory key to a safe filename.

    Keys like 'decisions/db' become 'decisions/db.md'.
    Keys already ending in .md are left as-is. An empty key, or one ending in a
    `/`, names no file and raises ``UnsafePathError``.
    """
    if not key.strip() or key.endswith("/"):
        raise UnsafePathError(f"not a valid key: {key!r}")
    if not key.endswith(".md"):
        key = key + ".md"
    return key


def _key_from_path(file_path: PurePath, base_dir: PurePath) -> str:
    """Extract a memory key from a file path relative to the base directory."""
    rel = file_path.relative_to(base_dir)
    # Keys are `/`-separated on every platform; str() would give `\` on Windows.
    key = rel.as_posix()
    if key.endswith(".md"):
        key = key[:-3]
    return key


# ── Markdown format ──────────────────────────────────────────────────────────


def parse_timestamp(value: object) -> datetime | None:
    """Read a frontmatter timestamp back as a datetime, or ``None``.

    ``serialize_memory`` writes timestamps with ``.isoformat()``, so YAML quotes
    them and returns a string on the next read. Hand-written or older files may
    carry a bare timestamp that YAML parses as a datetime, hence both branches.
    A naive value is read as UTC, so every stamp this returns is comparable with
    every other one — a mixed list of aware and naive stamps raises on sort.
    """
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _file_mtime(path: Path | None) -> datetime | None:
    """``path``'s modification time as an aware UTC datetime, or ``None``."""
    if path is None:
        return None
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    except OSError:
        return None


def recover_timestamps(meta: dict[str, Any], path: Path | None = None) -> tuple[datetime, datetime]:
    """A memory's ``(created_at, updated_at)``, recovered — never invented.

    Frontmatter first; then the other stamp; then the file's mtime; only an
    unreadable file with no stamps at all falls back to the epoch. Read time is
    not a candidate: "now" is always the newest value there is, so substituting
    it re-dates the memory on every read and pins it to whichever end of a
    time-sorted list "newest" lands on.
    """
    created = parse_timestamp(meta.get("created_at"))
    updated = parse_timestamp(meta.get("updated_at"))
    if created is None or updated is None:
        mtime = _file_mtime(path)
        created = created or updated or mtime or _EPOCH
        if updated is None:
            # A restore or `cp -p` can leave an mtime behind the created stamp;
            # never report a memory as last updated before it existed.
            updated = max(mtime, created) if mtime else created
    return created, updated


def serialize_memory(
    content: str,
    *,
    key: str,
    created_by: str,
    updated_by: str | None = None,
    version: int = 1,
    tags: list[str] | None = None,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> str:
    """Serialize a memory to markdown with YAML frontmatter."""
    now = datetime.now(UTC)
    meta: dict[str, Any] = {
        "key": key,
        "created_by": created_by,
        "version": version,
        "created_at": (created_at or now).isoformat(),
        "updated_at": (updated_at or now).isoformat(),
    }
    if updated_by:
        meta["updated_by"] = updated_by
    if tags:
        meta["tags"] = tags
    if extra_meta:
        meta.update(extra_meta)

    frontmatter = yaml.dump(meta, default_flow_style=False, sort_keys=False).strip()
    return f"---\n{frontmatter}\n---\n{content}\n"


def parse_memory(text: str) -> tuple[dict[str, Any], str]:
    """Parse a markdown file into (frontmatter_dict, content_body).

    Returns ({}, content) if no frontmatter is found.
    """
    match = re.match(r"^---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    if not match:
        return {}, text.strip()
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError:
        meta = {}
    return meta, match.group(2).strip()


# ── Parsed-file cache ────────────────────────────────────────────────────────
#
# Parsing a memory's YAML frontmatter is most of what listing a room costs, and
# the app lists memories on every poll. A file is parsed again only when its
# stamp (modification and change times, size, inode) changes; otherwise its last
# parse is reused. The file stays the source of truth: a write, an edit on disk
# or a restore changes the stamp, and the next read parses it afresh.

#: How many parsed files the hub keeps, oldest dropped first.
PARSE_CACHE_MAX = 20_000
#: How long after a change a file's parse isn't cached (see ``parse_memory_file``).
RACY_WINDOW_NS = 2_000_000_000
_parse_cache: OrderedDict[str, tuple[tuple[int, int, int, int], dict[str, Any], str]] = (
    OrderedDict()
)
_parse_lock = threading.Lock()


def parse_memory_file(path: Path) -> tuple[dict[str, Any], str]:
    """``parse_memory`` of the file at ``path``, from cache when it hasn't changed.

    Each call gets its own copy of the metadata, so a caller that edits it (as
    ``list_memory_files`` does) can't change what the next caller sees.
    """
    stat = path.stat()
    key = str(path)
    stamp = (stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, stat.st_ino)
    with _parse_lock:
        hit = _parse_cache.get(key)
        if hit is not None and hit[0] == stamp:
            _parse_cache.move_to_end(key)
            return copy.deepcopy(hit[1]), hit[2]
    meta, content = parse_memory(path.read_text(encoding="utf-8"))
    # A file changed in the last moment isn't cached yet: a second same-size
    # write inside the filesystem's timestamp resolution (a second or two on
    # some filesystems) would leave its stamp unchanged. Once it has settled,
    # any later change moves the stamp. Git treats its index the same way.
    if time.time_ns() - stat.st_mtime_ns >= RACY_WINDOW_NS:
        with _parse_lock:
            _parse_cache[key] = (stamp, copy.deepcopy(meta), content)
            _parse_cache.move_to_end(key)
            while len(_parse_cache) > PARSE_CACHE_MAX:
                _parse_cache.popitem(last=False)
    return meta, content


# ── Change counters ──────────────────────────────────────────────────────────
#
# A count per folder of memories, raised by every write and delete through this
# module. Something derived from a whole room (the knowledge graph) keeps what it
# built with the count it saw and builds again once the count has moved, so a
# read in between costs nothing. A file changed on disk by hand moves no count;
# `POST /rooms/{room}/reindex` (the step after one) moves it.

_changes: dict[str, int] = {}


def changes_in(base_dir: Path) -> int:
    """How many memory writes and deletes ``base_dir`` has seen in this process."""
    return _changes.get(str(base_dir.resolve()), 0)


def note_change(base_dir: Path) -> None:
    """Count a change to the memories under ``base_dir``."""
    key = str(base_dir.resolve())
    _changes[key] = _changes.get(key, 0) + 1


# ── File operations ──────────────────────────────────────────────────────────


def write_memory_file(
    base_dir: Path,
    key: str,
    content: str,
    *,
    created_by: str,
    updated_by: str | None = None,
    version: int = 1,
    tags: list[str] | None = None,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    extra_meta: dict[str, Any] | None = None,
) -> Path:
    """Write a memory as a markdown file. Creates parent directories as needed.

    The version it replaces is retained in the folder's history first
    (``memory_history``), unless this write changes neither its text nor its
    version (a lease re-dated, say).
    """
    file_path = contained(base_dir, _sanitize_filename(key))
    file_path.parent.mkdir(parents=True, exist_ok=True)
    if file_path.exists():
        old_text = file_path.read_text(encoding="utf-8")
        old_meta, old_body = parse_memory(old_text)
        if old_body != content.strip() or old_meta.get("version") != version:
            memory_history.record(
                base_dir,
                key,
                meta=old_meta,
                body=old_body,
                text=old_text,
                event=memory_history.REPLACED,
                replaced_by=updated_by or created_by,
            )

    text = serialize_memory(
        content,
        key=key,
        created_by=created_by,
        updated_by=updated_by,
        version=version,
        tags=tags,
        created_at=created_at,
        updated_at=updated_at,
        extra_meta=extra_meta,
    )
    file_path.write_text(text, encoding="utf-8")
    note_change(base_dir)
    logger.debug("Wrote memory file: %s", file_path)
    return file_path


def read_memory_file(base_dir: Path, key: str) -> tuple[dict[str, Any], str] | None:
    """Read a memory file by key. Returns (metadata, content) or None if not found."""
    try:
        file_path = contained(base_dir, _sanitize_filename(key))
    except UnsafePathError:
        return None
    if not file_path.exists():
        return None
    return parse_memory_file(file_path)


def delete_memory_file(base_dir: Path, key: str, *, by: str | None = None) -> bool:
    """Delete a memory file by key, retaining its last version in the folder's
    history so it can be restored. Returns True if the file existed."""
    try:
        file_path = contained(base_dir, _sanitize_filename(key))
    except UnsafePathError:
        return False
    if file_path.exists():
        old_text = file_path.read_text(encoding="utf-8")
        old_meta, old_body = parse_memory(old_text)
        memory_history.record(
            base_dir,
            key,
            meta=old_meta,
            body=old_body,
            text=old_text,
            event=memory_history.DELETED,
            replaced_by=by,
        )
        file_path.unlink()
        note_change(base_dir)
        # Clean up empty parent directories
        _cleanup_empty_dirs(file_path.parent, base_dir)
        return True
    return False


def list_memory_files(
    base_dir: Path,
    prefix: str | None = None,
    limit: int | None = 1000,
) -> list[tuple[str, dict[str, Any], str]]:
    """List memory files, optionally filtered by key prefix.

    Returns list of (key, metadata, content) tuples, sorted by updated_at desc.
    """
    if not base_dir.exists():
        return []

    if prefix:
        if not (base_dir / prefix).resolve().is_relative_to(base_dir.resolve()):
            return []
        # Prefix might be "decisions/" — search in that subdirectory
        search_dir = base_dir / prefix.rstrip("/")
        if search_dir.is_dir():
            files = list(search_dir.rglob("*.md"))
        else:
            # Could be partial prefix like "dec" — search parent
            parent = base_dir / Path(prefix).parent if "/" in prefix else base_dir
            pattern = Path(prefix).name + "*.md"
            files = list(parent.glob(pattern)) if parent.exists() else []
    else:
        files = list(base_dir.rglob("*.md"))

    dated: list[tuple[datetime, tuple[str, dict[str, Any], str]]] = []
    for f in files:
        try:
            meta, content = parse_memory_file(f)
            key = _key_from_path(f, base_dir)
        except Exception:
            logger.warning("Failed to read memory file: %s", f)
            continue
        # Normalize the stamps into the meta every caller reads, so a file
        # missing one (or carrying a bare timestamp YAML hands back as a
        # datetime rather than a string) can neither sort to an end it doesn't
        # belong at nor raise comparing a str against a datetime.
        created, updated = recover_timestamps(meta, f)
        meta["created_at"] = created.isoformat()
        meta["updated_at"] = updated.isoformat()
        dated.append((updated, (key, meta, content)))

    dated.sort(key=lambda item: item[0], reverse=True)
    return [entry for _, entry in dated[:limit]]


def _cleanup_empty_dirs(directory: Path, stop_at: Path) -> None:
    """Remove empty directories up the tree, stopping at stop_at."""
    current = directory
    while current != stop_at and current.is_dir():
        try:
            current.rmdir()  # Only succeeds if empty
            current = current.parent
        except OSError:
            break


def ensure_room_structure(room_dir: Path) -> None:
    """Ensure standard namespace subdirectories exist for a room.

    These are the structured *memory* namespaces. Note agents/ is excluded
    from embedding (it's room storage, not a knowledge surface) and created
    lazily by ``mycelium agent create`` rather than pre-seeded here.
    """
    for subdir in (
        "decisions",
        "failed",
        "status",
        "context",
        "work",
        "procedures",
        "log",
    ):
        (room_dir / subdir).mkdir(parents=True, exist_ok=True)


def remove_room_dir(room_name: str) -> bool:
    """Remove a room's directory tree and any session sub-room directories.

    Session sub-rooms follow the pattern ``{room_name}:session:*`` and are
    stored as sibling directories alongside the parent room directory.  They
    are orphaned when the parent is deleted, so we clean them up here too.

    Returns True if the primary room directory existed.
    """
    import shutil

    rooms_dir = get_data_dir() / "rooms"
    room_dir = rooms_dir / room_name
    existed = room_dir.exists()
    if existed:
        shutil.rmtree(room_dir)
        note_change(room_dir)

    # Remove session sub-rooms: same-prefix directories with ":session:" suffix.
    prefix = room_name + ":session:"
    if rooms_dir.exists():
        for child in list(rooms_dir.iterdir()):
            if child.is_dir() and child.name.startswith(prefix):
                shutil.rmtree(child)

    return existed


def _is_session_dir(name: str) -> bool:
    """Coordination-session sub-rooms follow ``{parent}:session:{short}``."""
    return ":session:" in name


def room_id(room_name: str) -> int:
    """Stable positive int id for a room, derived from its name via CRC32.

    The frontend keys rooms by name, not id.
    """
    return zlib.crc32(room_name.encode()) & 0x7FFFFFFF


def room_exists(room_name: str) -> bool:
    """True if the room's directory exists on disk."""
    try:
        return room_path(room_name).is_dir()
    except UnsafePathError:
        return False


def canonical_room_name(room_name: str) -> str:
    """The spelling a room was made with, for any spelling of its name.

    A room's name ignores case: ``marc`` finds the room made as ``Marc``. On
    macOS and Windows, whose disks ignore case, both spellings are one folder,
    so anything keyed by the string (its live channel, its stream) has to use
    one spelling too, or a message sent to one never reaches a reader of the
    other. A name that matches no room, or more than one (two spellings made
    on a disk that keeps case apart), is returned as given.
    """
    rooms_dir = get_data_dir() / "rooms"
    try:
        names = [child.name for child in rooms_dir.iterdir() if child.is_dir()]
    except OSError:
        return room_name
    if room_name in names:
        return room_name
    folded = room_name.casefold()
    matches = [n for n in names if n.casefold() == folded]
    return matches[0] if len(matches) == 1 else room_name


def same_room(a: str | None, b: str | None) -> bool:
    """Whether two spellings name one room (``canonical_room_name``)."""
    if a is None or b is None:
        return a == b
    return a == b or canonical_room_name(a) == canonical_room_name(b)


def list_room_names() -> list[str]:
    """Names of all real rooms (excludes coordination-session sub-rooms)."""
    rooms_dir = get_data_dir() / "rooms"
    if not rooms_dir.exists():
        return []
    return sorted(
        child.name
        for child in rooms_dir.iterdir()
        if child.is_dir() and not _is_session_dir(child.name)
    )


def write_room_meta(room_name: str, meta: dict[str, Any]) -> None:
    """Persist a room's metadata sidecar (``.room.json``)."""
    room_dir = get_room_dir(room_name)
    (room_dir / ROOM_META_FILENAME).write_text(
        json.dumps(meta, default=str, indent=2), encoding="utf-8"
    )


def read_room_meta(room_name: str) -> dict[str, Any] | None:
    """Read a room's metadata, or None if the room directory doesn't exist.

    Synthesizes sensible defaults when the sidecar is missing (a room dir that
    predates the sidecar): creation time from the directory mtime, public and
    persistent by default.
    """
    room_dir = get_data_dir() / "rooms" / room_name
    if not room_dir.is_dir():
        return None

    meta_path = room_dir / ROOM_META_FILENAME
    stored: dict[str, Any] = {}
    if meta_path.exists():
        try:
            stored = json.loads(meta_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            logger.warning("Malformed room meta for %s; using defaults", room_name)

    created_at = stored.get("created_at")
    if not created_at:
        # A room dir predating the sidecar. Prefer the sidecar's own mtime (stable
        # — written once at creation); fall back to the dir mtime only when there's
        # no sidecar at all. The dir mtime bumps whenever a child file changes (the
        # search index rewrites on startup), so on its own it drifts to "just now"
        # on every restart.
        fallback_path = meta_path if meta_path.exists() else room_dir
        created_at = datetime.fromtimestamp(fallback_path.stat().st_mtime, tz=UTC).isoformat()

    return {
        "id": room_id(room_name),
        "name": room_name,
        "description": stored.get("description"),
        "is_public": stored.get("is_public", True),
        "owner": stored.get("owner"),
        "members": [m for m in stored.get("members") or [] if isinstance(m, str)],
        "is_persistent": stored.get("is_persistent", True),
        "mas_id": stored.get("mas_id"),
        "workspace_id": stored.get("workspace_id"),
        "title": stored.get("title"),
        "pattern": stored.get("pattern"),
        "pattern_task": stored.get("pattern_task"),
        "created_at": created_at,
    }


def value_to_content(value: dict | str) -> str:
    """Convert a memory value (dict or string) to markdown content text."""
    if isinstance(value, str):
        return value
    # For dicts, extract "text" field if present, otherwise dump as YAML
    if "text" in value:
        return str(value["text"])
    return yaml.dump(value, default_flow_style=False, sort_keys=False).strip()
