# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A frozen block: what ``memory set`` ran for a fence, and what it found.

Each type the TUI knows has its own shape to draw from: a file tree
(:mod:`.tree`), a diff (:mod:`.diff`), an excerpt of a file, a list of
commits, or a test run's summary. A type the TUI doesn't know is drawn as
its plain text.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mycelium.tui.state.blocks.diff import Diff
from mycelium.tui.state.blocks.tree import Tree

#: The fence language of every block.
FENCE = "mycelium-render"


@dataclass(frozen=True)
class Facts:
    """Where and when the command ran: the agent's checkout at save."""

    head: str | None = None
    branch: str | None = None
    #: Whether the checkout had uncommitted changes; None when it wasn't said.
    dirty: bool | None = None
    exit_code: int | None = None
    at: datetime | None = None
    handle: str | None = None


@dataclass(frozen=True)
class Run:
    """A ``test-run``."""

    summary: str
    #: The last lines of the run's output, when it failed.
    tail: tuple[str, ...] = ()


@dataclass(frozen=True)
class Excerpt:
    """A ``git-show``: lines of a file at a commit, by their real numbers."""

    path: str
    at: str | None
    lines: tuple[tuple[int, str], ...] = ()
    #: How many lines the whole file has.
    file_lines: int | None = None


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    author: str = ""
    #: Who made it in the room, from its ``Mycelium-Handle`` trailer.
    handle: str | None = None
    at: datetime | None = None


@dataclass(frozen=True)
class Log:
    """A ``git-log``: the commits in a range, newest first."""

    commits: tuple[Commit, ...] = ()
    #: How many commits the range holds, which can be more than were kept.
    total: int | None = None


#: What a type the TUI knows is drawn from.
Drawn = Tree | Run | Diff | Excerpt | Log


@dataclass(frozen=True)
class Block:
    """One fence's frozen result."""

    #: The fence's text as written, which matches it to its fence.
    source: str
    type: str
    command: str
    facts: Facts
    #: Its plain-text form, drawn for a type the TUI doesn't know.
    text: str = ""
    drawn: Drawn | None = None


def source_key(source: str) -> str:
    """A fence's text as it's matched: without the newline that ends it."""
    return source.rstrip("\n")


def argument(source: str, name: str) -> str | None:
    """The value a fence's text gives ``name`` (``range: main..HEAD``)."""
    for written in source.splitlines():
        said, colon, value = written.partition(":")
        if colon and said.strip() == name:
            return value.strip() or None
    return None


def passed(block: Block) -> bool | None:
    """Whether a run passed, by its exit code; None when it wasn't said."""
    code = block.facts.exit_code
    return None if code is None else code == 0
