# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The blocks a reader acts on: a check to tick and a follow-up to file as
a task.

Nothing runs for these. The agent writes a ``mycelium-check`` fence, who
it's for (``for:``) then what to confirm, or a ``mycelium-follow-up``
fence, who it's for and a ``title:``, then any description. What readers
did is kept in the memory's frontmatter beside the frozen blocks: who
ticked a check and when, or the task a follow-up was filed as, so it can't
be filed twice.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

#: The fence of each, by the kind its action records.
FENCES = {"check": "mycelium-check", "follow-up": "mycelium-follow-up"}


@dataclass(frozen=True)
class Ticked:
    by: str
    at: datetime | None = None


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
    #: What it says after its title.
    description: str = ""
    filed: Filed | None = None


Interactive = Check | FollowUp


def fields(source: str, names: frozenset[str]) -> tuple[dict[str, str], str]:
    """A fence's leading ``name: value`` lines for ``names``, and the text
    after them. A name said again keeps what was said first."""
    found: dict[str, str] = {}
    lines = source.splitlines()
    at = 0
    for at, line in enumerate(lines):  # noqa: B007 - where the fields end is kept
        name, colon, value = line.partition(":")
        name = name.strip().lower()
        if not colon or name not in names:
            break
        found.setdefault(name, value.strip())
    else:
        at = len(lines)
    return found, "\n".join(lines[at:]).strip()


def interactive(fence: str, source: str) -> Check | FollowUp | None:
    """The block a ``fence`` of ``source`` writes, with no reader's state
    yet; None for any other fence, or one missing what it needs."""
    match fence:
        case "mycelium-check":
            said, text = fields(source, frozenset({"for"}))
            if text:
                return Check(source, text, _reader(said))
        case "mycelium-follow-up":
            said, text = fields(source, frozenset({"for", "title"}))
            if said.get("title"):
                return FollowUp(source, said["title"], _reader(said), text)
    return None


def _reader(said: dict[str, str]) -> str | None:
    return said.get("for", "").removeprefix("@") or None


@dataclass(frozen=True)
class Acted:
    """What readers did with one interactive block, as the memory keeps it."""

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
