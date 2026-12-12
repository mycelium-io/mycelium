# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's memory as the TUI holds it: what the picker lists, the files
put in the room, and a page as the peek shows it, with the memories it links to and those that link to it
(``GET /memory/{key}`` and ``/links``, as the app's memory page reads them).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from mycelium.tui.state.blocks.interactive import Acted
from mycelium.tui.state.blocks.model import Block, BlockRef
from mycelium.tui.state.model import Handle, MemoryKey


@dataclass(frozen=True)
class Listing:
    """One memory as the picker lists it."""

    key: MemoryKey
    title: str
    updated_at: datetime
    by: Handle | None = None
    #: What ``/memory`` sends back, so a write replaces only what was shown.
    version: int | None = None


@dataclass(frozen=True)
class Skill:
    """One of the room's skills, as ``/`` completion lists it."""

    name: str
    description: str = ""


@dataclass(frozen=True)
class Link:
    """One link of a page: where it goes (or, linked from, where it comes from)."""

    key: MemoryKey
    #: How it reads: the key, with the heading it points at.
    label: str
    #: The relation the link names (``part-of``), else its kind (``wiki``).
    kind: str
    #: Why it doesn't resolve, for a link to nothing.
    error: str | None = None


@dataclass(frozen=True)
class Page:
    key: MemoryKey
    text: str
    version: int
    by: Handle | None
    updated_at: datetime | None
    tags: tuple[str, ...] = ()
    #: "Links to", in the order the page names them.
    outbound: tuple[Link, ...] = ()
    #: "Referenced by".
    backlinks: tuple[Link, ...] = ()
    #: What ``memory set`` froze for its ``mycelium-render`` fences.
    blocks: tuple[Block, ...] = ()
    #: What readers did with its checks and follow-ups, by the fence's text.
    acted: Mapping[BlockRef, Acted] = field(default_factory=dict)


@dataclass(frozen=True)
class Upload:
    """A file put in the room: a memory under ``uploads/``, linked as one."""

    key: MemoryKey
    filename: str
    #: What the hub calls it: ``image``, ``pdf``, ``text``, ...
    kind: str
    size: int
    by: Handle | None
    at: datetime
