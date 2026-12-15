# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""How ``/task`` reads its line into a task: the board's capture grammar, as
the app reads it (``lib/board/capture.ts``, ``lib/board/file-capture.ts``).

The sigils are the ones people already type in chat: ``@ana`` is who it's
for, ``!`` to ``!!!`` (or a word like ``urgent`` or ``someday``) its
priority, ``#tag`` a tag, ``#123`` what blocks it, and a line ending in ``?``
is a decision to make rather than a task to do. The task is filed through the
tasks route, which mints its thread; what else the line set is written onto it
after, as ordinary fields.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: Each priority word or run of ``!``, and the priority it sets; the first
#: word that appears wins, in this order.
PRIORITY_WORDS: dict[str, str] = {
    "!": "high",
    "!!": "urgent",
    "!!!": "urgent",
    "urgent": "urgent",
    "asap": "urgent",
    "blocker": "urgent",
    "soon": "high",
    "nit": "low",
    "someday": "low",
}

#: The fields a line sets that ride along once the task exists.
EXTRA_FIELDS = ("priority", "tags", "issue", "blocked_by")

# Letters are spelled out rather than case-folded, and whitespace is any
# Unicode space, as JavaScript's patterns read them: Python's IGNORECASE
# lets ``[a-z]`` match ``ſ`` and the Kelvin sign, and its ASCII flag would
# narrow ``\s``.
_OWNER = re.compile(r"(?:^|\s)@([A-Za-z0-9][A-Za-z0-9._-]*)")
_BANG = re.compile(r"(?:^|\s)(!{1,3})(?=\s|\Z)")
_TAG = re.compile(r"(?:^|\s)#([A-Za-z][A-Za-z0-9._-]*)")
_ISSUE = re.compile(r"(?:^|\s)(#[0-9]+)(?=\s|\Z)")


@dataclass(frozen=True)
class Capture:
    """A line read: the task's title, who it's for, and what else it set."""

    title: str
    owner: str | None = None
    decision: bool = False
    fields: dict[str, Any] = field(default_factory=dict)


def read(line: str) -> Capture:
    """``line`` as a task."""
    title = line
    owner = _OWNER.search(line)
    if owner:
        title = title.replace(owner.group(), " ", 1)
    fields: dict[str, Any] = {"priority": _priority(line)}
    bang = _BANG.search(line)
    if bang:
        title = title.replace(bang.group(), " ", 1)
    tags = []
    for tag in _TAG.finditer(line):
        tags.append(tag.group(1))
        title = title.replace(tag.group(), " ", 1)
    if tags:
        fields["tags"] = tags
    issue = _ISSUE.search(line)
    if issue:
        fields["issue"] = issue.group(1)
        fields["blocked_by"] = [issue.group(1)]
        title = title.replace(issue.group(), " ", 1)
    return Capture(
        title=re.sub(r"\s{2,}", " ", title).strip(),
        owner=owner.group(1) if owner else None,
        # A question is a decision to route, not a task to do.
        decision=bool(re.search(r"\?\s*\Z", line.strip())),
        fields=fields,
    )


def _priority(line: str) -> str:
    bang = _BANG.search(line)
    if bang:
        return PRIORITY_WORDS.get(bang.group(1), "high")
    for word, level in PRIORITY_WORDS.items():
        if word.isalpha() and re.search(rf"\b{word}\b", line, re.IGNORECASE | re.ASCII):
            return level
    return "normal"


def request(capture: Capture, actor: str) -> dict[str, str]:
    """What the tasks route is sent: the title, who files it, who it's for,
    and where a decision lives."""
    out = {"title": capture.title, "handle": actor}
    if capture.owner:
        out["assignee"] = capture.owner
    if capture.decision:
        out["key"] = f"decisions/{_slug(capture.title)}"
    return out


def extra(capture: Capture) -> dict[str, Any]:
    """The fields to write onto the new task, beyond what creating it set."""
    return {
        name: capture.fields[name]
        for name in EXTRA_FIELDS
        if capture.fields.get(name) is not None
        and not (name == "priority" and capture.fields[name] == "normal")
    }


def _slug(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:48].rstrip("-") or "decision"
