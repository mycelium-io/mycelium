# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's frozen blocks, read from its frontmatter
(:mod:`..state.blocks`).

``memory set`` keeps them under one frontmatter key, a list with an entry per
block it ran, and the hub hands that back in ``MemoryRead.meta`` like any
frontmatter it doesn't manage. Any agent can write that frontmatter, so an
entry is read field by field: one that isn't a block is left out, and a
field of the wrong shape reads as unsaid rather than failing the page.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from mycelium.tui.state.blocks import (
    Block,
    Facts,
    FileStatus,
    Folded,
    Run,
    Totals,
    Tree,
    TreeFile,
)

#: The frontmatter key ``memory set`` keeps the frozen blocks under.
KEY = "mycelium-render"


def blocks(meta: Mapping[str, Any]) -> tuple[Block, ...]:
    """Each frozen block in a memory's frontmatter, in the order kept."""
    listed = meta.get(KEY)
    if not isinstance(listed, list):
        return ()
    return tuple(b for entry in listed if (b := _block(entry)) is not None)


def _block(entry: Any) -> Block | None:  # noqa: ANN401 - room-written JSON
    if not isinstance(entry, dict):
        return None
    source, kind = _str(entry.get("source")), _str(entry.get("type"))
    if source is None or not kind:
        return None
    data = entry.get("data")
    data = data if isinstance(data, dict) else {}
    return Block(
        source=source,
        type=kind,
        command=_str(entry.get("command")) or "",
        facts=_facts(entry.get("facts")),
        text=_str(entry.get("text")) or "",
        drawn=_drawn(kind, data),
    )


def _drawn(kind: str, data: Mapping[str, Any]) -> Tree | Run | None:
    match kind:
        case "git-tree":
            return Tree(
                files=tuple(f for f in map(_file, _list(data.get("files"))) if f is not None),
                folded=tuple(f for f in map(_folded, _list(data.get("folded"))) if f is not None),
                totals=_totals(data.get("totals")),
            )
        case "test-run":
            summary = _str(data.get("summary"))
            if summary is None:
                return None
            return Run(
                summary, tuple(s for s in map(_str, _list(data.get("tail"))) if s is not None)
            )
    return None


def _facts(value: Any) -> Facts:  # noqa: ANN401 - room-written JSON
    if not isinstance(value, dict):
        return Facts()
    dirty = value.get("dirty")
    return Facts(
        head=_str(value.get("head")),
        branch=_str(value.get("branch")),
        dirty=dirty if isinstance(dirty, bool) else None,
        exit_code=_int(value.get("exit_code")),
        at=_time(value.get("at")),
        handle=(_str(value.get("handle")) or "").removeprefix("@") or None,
    )


def _file(value: Any) -> TreeFile | None:  # noqa: ANN401 - room-written JSON
    if not isinstance(value, dict):
        return None
    path = _str(value.get("path"))
    try:
        status = FileStatus(value.get("status"))
    except ValueError:
        return None
    if not path:
        return None
    return TreeFile(
        path=path,
        status=status,
        # Null for a binary file, which git doesn't count in lines.
        added=_int(value.get("added")),
        deleted=_int(value.get("deleted")),
        test_of=_str(value.get("test_of")) or None,
    )


def _folded(value: Any) -> Folded | None:  # noqa: ANN401 - room-written JSON
    if not isinstance(value, dict):
        return None
    label = _str(value.get("label"))
    if not label:
        return None
    return Folded(
        label=label,
        files=tuple(p for p in map(_str, _list(value.get("files"))) if p),
        added=_int(value.get("added")) or 0,
        deleted=_int(value.get("deleted")) or 0,
    )


def _totals(value: Any) -> Totals | None:  # noqa: ANN401 - room-written JSON
    if not isinstance(value, dict):
        return None
    files = _int(value.get("files"))
    if files is None:
        return None
    return Totals(files, _int(value.get("added")) or 0, _int(value.get("deleted")) or 0)


def _str(value: Any) -> str | None:  # noqa: ANN401 - room-written JSON
    return value if isinstance(value, str) else None


def _int(value: Any) -> int | None:  # noqa: ANN401 - room-written JSON
    # A bool is an int to Python, never a count or an exit code here.
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _list(value: Any) -> list[Any]:  # noqa: ANN401 - room-written JSON
    return value if isinstance(value, list) else []


def _time(value: Any) -> datetime | None:  # noqa: ANN401 - room-written JSON
    """An ISO 8601 time with its zone; a time without one isn't trusted to
    say when, so it reads as unsaid."""
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return at if at.tzinfo is not None else None
