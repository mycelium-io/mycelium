# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's memory as the TUI holds it: what the picker lists, and a page
as the peek shows it, with the memories it links to and those that link to it
(``GET /memory/{key}`` and ``/links``, as the app's memory page reads them).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mycelium.tui.state.model import Handle, MemoryKey


@dataclass(frozen=True)
class Listing:
    """One memory as the picker lists it."""

    key: MemoryKey
    title: str
    updated_at: datetime
    by: Handle | None = None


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
