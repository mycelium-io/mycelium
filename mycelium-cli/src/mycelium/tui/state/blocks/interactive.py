# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The blocks a reader acts on: a check to tick and a follow-up to file as
a task.

They're written in the same ``mycelium-render`` fence as the frozen blocks,
as ``type: check`` or ``type: follow-up``, and nothing runs for them, so
they never have a frozen entry. A check names who it's for and what to
confirm (``text:``, or the lines after its fields); a follow-up names who
it's for and its ``title:``, then any description. What readers did is kept
in the memory's frontmatter beside the frozen blocks: who ticked a check,
when and at which version, or the task a follow-up was filed as, so it
can't be filed twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

CHECK = "check"
FOLLOW_UP = "follow-up"

#: The fields a check's or a follow-up's fence can say.
FIELDS = frozenset({"type", "for", "text", "title"})


@dataclass(frozen=True)
class Ticked:
    by: str
    at: datetime | None = None
    #: The memory's version the reader saw when they ticked it.
    version: int | None = None


@dataclass(frozen=True)
class Filed:
    #: The task's memory key.
    key: str
    by: str | None = None
    at: datetime | None = None


@dataclass(frozen=True)
class Check:
    source: str
    text: str
    #: Who it's for, without the ``@``.
    reader: str | None = None
    ticked: Ticked | None = None


@dataclass(frozen=True)
class FollowUp:
    source: str
    title: str
    #: Who it's for, without the ``@``.
    reader: str | None = None
    #: What it says beyond its title.
    description: str = ""
    filed: Filed | None = None


Interactive = Check | FollowUp


def fields(source: str) -> tuple[dict[str, str], str]:
    """A fence's leading ``name: value`` lines, and the text after them.
    A name said again keeps what was said first."""
    found: dict[str, str] = {}
    lines = source.splitlines()
    at = len(lines)
    for i, line in enumerate(lines):
        name, colon, value = line.partition(":")
        name = name.strip().lower()
        if not colon or name not in FIELDS:
            at = i
            break
        found.setdefault(name, value.strip())
    return found, "\n".join(lines[at:]).strip()


def interactive(source: str) -> Interactive | None:
    """The check or follow-up a fence of ``source`` writes, with no reader's
    state yet; None for any other type, or one missing what it needs."""
    said, rest = fields(source)
    reader = said.get("for", "").removeprefix("@") or None
    text = said.get("text") or rest
    match said.get("type"):
        case "check" if text:
            return Check(source, text, reader)
        case "follow-up" if said.get("title"):
            return FollowUp(source, said["title"], reader, text)
    return None


@dataclass(frozen=True)
class Acted:
    """What readers did with one check or follow-up, as the memory keeps it."""

    ticked: Ticked | None = None
    filed: Filed | None = None


def acted_on(block: Interactive, acted: Acted | None) -> Interactive:
    """``block`` with what readers did to it."""
    if acted is None:
        return block
    match block:
        case Check():
            return Check(block.source, block.text, block.reader, acted.ticked)
        case FollowUp():
            return FollowUp(block.source, block.title, block.reader, block.description, acted.filed)
