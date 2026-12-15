# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The ``git-show`` block: a file at a commit, an excerpt with its real line
numbers."""

from __future__ import annotations

import re
from typing import Any

_LINES = re.compile(r"^(?P<start>\d+)(?:\s*-\s*(?P<end>\d+))?$")

#: Lines shown when the block names no range.
WHOLE_FILE_LINES = 200


class LinesError(ValueError):
    """A ``lines:`` value that isn't a line or a range of lines."""


def line_range(spec: str) -> tuple[int, int | None]:
    """``40-80`` or ``40`` as (first, last); empty is the file from the top."""
    if not spec:
        return 1, None
    m = _LINES.match(spec.strip())
    if not m or int(m.group("start")) < 1:
        msg = f"`lines: {spec}` should be a line like 40 or a range like 40-80"
        raise LinesError(msg)
    start = int(m.group("start"))
    end = int(m.group("end")) if m.group("end") else start
    if end < start:
        msg = f"`lines: {spec}` ends before it starts"
        raise LinesError(msg)
    return start, end


def excerpt_of(content: str, path: str, at: str, spec: str) -> dict[str, Any]:
    """The ``data`` a ``git-show`` block freezes: the lines asked for, each
    with its number in the file."""
    lines = content.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    start, end = line_range(spec)
    last = min(end if end is not None else start + WHOLE_FILE_LINES - 1, len(lines))
    return {
        "path": path,
        "at": at,
        "start": start,
        "end": last,
        "file_lines": len(lines),
        "lines": [{"n": n, "text": lines[n - 1]} for n in range(start, last + 1)],
    }


def text_of(data: dict[str, Any]) -> str:
    """The excerpt as plain text, numbered."""
    width = len(str(data["end"])) if data["lines"] else 1
    head = f"{data['path']} @ {data['at'][:7]}, lines {data['start']}-{data['end']} of {data['file_lines']}"
    return "\n".join([head, *(f"{ln['n']:>{width}}  {ln['text']}" for ln in data["lines"])])
