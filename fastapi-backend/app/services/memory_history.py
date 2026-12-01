# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every version of a memory a write replaced or a delete removed.

One append-only file per folder of memories (``.history.jsonl``, beside the
search and link indexes), one line per version that stopped being current:
the memory's whole file as it was, with its key, version, who wrote it and
when, and who replaced or removed it and when. A memory's ``.md`` file stays
the only copy of its current version; the history holds the ones before it,
and nothing ever rewrites a line.

``filesystem.write_memory_file`` and ``delete_memory_file`` call
:func:`record`, so every writer (the memory route, the board, the hub's own
records) retains history without knowing about it. Reading one key's versions
goes through an index of byte offsets built from the file once per process
and updated as lines are added, so a read never scans the whole file twice.
"""

import json
import logging
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

HISTORY_FILENAME = ".history.jsonl"

#: Why a version stopped being current.
REPLACED = "replaced"
DELETED = "deleted"


@dataclass(frozen=True)
class Entry:
    """One past version, without its text."""

    key: str
    version: int
    by: str | None
    at: str | None
    event: str
    replaced_by: str | None
    replaced_at: str
    bytes: int
    lines: int
    offset: int


@dataclass
class _Index:
    size: int
    entries: dict[str, list[Entry]]


_lock = threading.Lock()
_indexes: dict[str, _Index] = {}


def history_path(base_dir: Path) -> Path:
    """Where ``base_dir``'s history is retained."""
    return base_dir / HISTORY_FILENAME


def body_size(body: str) -> tuple[int, int]:
    """A body's size in bytes and lines, as a history entry reports it."""
    return len(body.encode("utf-8")), (body.count("\n") + 1 if body else 0)


def _entry(line: dict[str, Any], offset: int) -> Entry:
    body_bytes, body_lines = line.get("size") or (0, 0)
    return Entry(
        key=str(line["key"]),
        version=int(line.get("version") or 0),
        by=line.get("by"),
        at=line.get("at"),
        event=str(line.get("event") or REPLACED),
        replaced_by=line.get("replaced_by"),
        replaced_at=str(line.get("replaced_at") or ""),
        bytes=int(body_bytes),
        lines=int(body_lines),
        offset=offset,
    )


def _build(path: Path) -> _Index:
    """Read ``path`` once into an index of each key's entries."""
    entries: dict[str, list[Entry]] = {}
    offset = 0
    with path.open("rb") as f:
        for raw in f:
            try:
                line = json.loads(raw)
                entries.setdefault(str(line["key"]), []).append(_entry(line, offset))
            except (ValueError, KeyError, TypeError):
                logger.warning("Skipping an unreadable line in %s at byte %d", path, offset)
            offset += len(raw)
    return _Index(size=offset, entries=entries)


def _index(path: Path) -> _Index:
    """``path``'s index, built again when the file isn't the size it was left at."""
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        size = 0
    found = _indexes.get(str(path))
    if found is None or found.size != size:
        found = _build(path) if size else _Index(size=0, entries={})
        _indexes[str(path)] = found
    return found


def record(
    base_dir: Path,
    key: str,
    *,
    meta: dict[str, Any],
    body: str,
    text: str,
    event: str,
    replaced_by: str | None,
) -> None:
    """Retain ``text``, the file of ``key``'s version that a write replaced or a delete removed."""
    path = history_path(base_dir)
    line = {
        "key": key,
        "version": meta.get("version", 1),
        "by": meta.get("updated_by") or meta.get("created_by"),
        "at": _stamp(meta.get("updated_at") or meta.get("created_at")),
        "event": event,
        "replaced_by": replaced_by,
        "replaced_at": datetime.now(UTC).isoformat(),
        "size": list(body_size(body)),
        "text": text,
    }
    data = (json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8")
    with _lock:
        index = _index(path)
        with path.open("ab") as f:
            f.write(data)
        index.entries.setdefault(key, []).append(_entry(line, index.size))
        index.size += len(data)


def _stamp(value: object) -> str | None:
    if value is None:
        return None
    return value.isoformat() if isinstance(value, datetime) else str(value)


def entries(base_dir: Path, key: str) -> list[Entry]:
    """``key``'s past versions, oldest first."""
    with _lock:
        return list(_index(history_path(base_dir)).entries.get(key, []))


def text_of(base_dir: Path, entry: Entry) -> str:
    """The file ``entry`` retained."""
    with history_path(base_dir).open("rb") as f:
        f.seek(entry.offset)
        return str(json.loads(f.readline())["text"])


def find(base_dir: Path, key: str, version: int) -> Entry | None:
    """The newest retained copy of ``key`` at ``version``, or ``None``."""
    for entry in reversed(entries(base_dir, key)):
        if entry.version == version:
            return entry
    return None


def last_version(base_dir: Path, key: str) -> int:
    """The highest version ``key`` has had, so a memory made again after a
    delete carries on from it rather than starting a second version 1."""
    return max((e.version for e in entries(base_dir, key)), default=0)
