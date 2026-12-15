# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's frozen blocks (:mod:`..state.blocks.model`).

``memory set`` keeps them under one frontmatter key, a list with an entry per
block it ran, and the hub hands that back in ``MemoryRead.meta`` like any
frontmatter it doesn't manage.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mycelium.tui.data.blocks import files
from mycelium.tui.data.blocks.values import count, handle, items, obj, text, time
from mycelium.tui.state.blocks.model import Block, Commit, Drawn, Excerpt, Facts, Log, Run

#: The frontmatter key ``memory set`` keeps the frozen blocks under.
KEY = "mycelium-render"


def blocks(meta: Mapping[str, Any]) -> tuple[Block, ...]:
    """Each frozen block in a memory's frontmatter, in the order kept."""
    return tuple(b for entry in items(meta.get(KEY)) if (b := _block(entry)) is not None)


def _block(entry: Any) -> Block | None:  # noqa: ANN401 - room-written JSON
    found = obj(entry)
    source, kind = text(found.get("source")), text(found.get("type"))
    if source is None or not kind:
        return None
    return Block(
        source=source,
        type=kind,
        command=text(found.get("command")) or "",
        facts=_facts(found.get("facts")),
        text=text(found.get("text")) or "",
        drawn=_drawn(kind, obj(found.get("data"))),
    )


def _drawn(kind: str, data: dict[str, Any]) -> Drawn | None:
    """What ``kind`` is drawn from; None when its data doesn't say, as for a
    block that couldn't run, which is drawn as its text (the error)."""
    match kind:
        case "git-tree" if isinstance(data.get("files"), list):
            return files.tree(data)
        case "git-diff" if isinstance(data.get("files"), list):
            return files.diff(data)
        case "test-run":
            return _run(data)
        case "git-show":
            return _excerpt(data)
        case "git-log" if isinstance(data.get("commits"), list):
            return _log(data)
    return None


def _facts(value: Any) -> Facts:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    dirty = found.get("dirty")
    return Facts(
        head=text(found.get("head")),
        branch=text(found.get("branch")),
        dirty=dirty if isinstance(dirty, bool) else None,
        exit_code=count(found.get("exit_code")),
        at=time(found.get("at")),
        handle=handle(found.get("handle")),
    )


def _run(data: dict[str, Any]) -> Run | None:
    summary = text(data.get("summary"))
    if summary is None:
        return None
    return Run(summary, tuple(s for s in map(text, items(data.get("tail"))) if s is not None))


def _excerpt(data: dict[str, Any]) -> Excerpt | None:
    path = text(data.get("path"))
    if not path:
        return None
    lines: list[tuple[int, str]] = []
    for line in items(data.get("lines")):
        found = obj(line)
        n, said = count(found.get("n")), text(found.get("text"))
        if n is not None and said is not None:
            lines.append((n, said))
    return Excerpt(path, text(data.get("at")), tuple(lines), count(data.get("file_lines")))


def _log(data: dict[str, Any]) -> Log:
    commits = tuple(c for c in map(_commit, items(data.get("commits"))) if c is not None)
    return Log(commits, count(data.get("total")))


def _commit(value: Any) -> Commit | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    sha, subject = text(found.get("sha")), text(found.get("subject"))
    if not sha or subject is None:
        return None
    return Commit(
        sha=sha,
        subject=subject,
        author=text(found.get("author")) or "",
        handle=handle(found.get("handle")),
        at=time(found.get("at")),
    )
