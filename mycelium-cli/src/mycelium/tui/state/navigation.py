# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where the person is, and where esc takes them back to.

A :class:`Route` is one view: the room's chat, or one of its threads. The
:class:`Trail` is the stack of them, so esc goes back the way they came and
switching room starts a fresh one. A :class:`Peek` sits beside whichever
view is up, and stays open as the person moves between them.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from mycelium.tui.state.model import Episode, Handle, MemoryKey, RoomName


@dataclass(frozen=True)
class RoomRoute:
    room: RoomName


@dataclass(frozen=True)
class ThreadRoute:
    room: RoomName
    episode: Episode


Route = RoomRoute | ThreadRoute


class Peek(StrEnum):
    """A view that opens beside the chat (``ctrl+x``, then its letter)."""

    BOARD = "board"
    #: A memory's page; following its links makes a trail of pages.
    MEMORY = "memory"
    #: Everything that happens in the room, one line each.
    STREAM = "stream"
    #: Who's in the room; an agent's terminal opens in it.
    AGENTS = "agents"
    #: Each agent's check-ins, fired by the hub.
    SCHEDULES = "schedules"
    #: What the room's messages linked to and named.
    LINKS = "links"


@dataclass(frozen=True)
class Trail:
    stack: tuple[Route, ...]
    peek: Peek | None = None
    #: The memory pages opened in the peek, the one shown last.
    pages: tuple[MemoryKey, ...] = ()
    #: The agent whose terminal the agents peek shows.
    watching: Handle | None = None
    #: The blocks unfolded on the page shown, by their fence's text.
    unfolded: frozenset[str] = frozenset()

    @classmethod
    def at(cls, room: RoomName, *, peek: Peek | None = None) -> Trail:
        """A fresh trail in ``room``'s chat, with ``peek`` open beside it. A
        memory page is its room's, so it doesn't come along."""
        return cls((RoomRoute(room),), None if peek is Peek.MEMORY else peek)

    @property
    def here(self) -> Route:
        return self.stack[-1]

    @property
    def room(self) -> RoomName:
        return self.stack[0].room

    def to(self, route: Route) -> Trail:
        """Go to ``route``. Going where you already are changes nothing."""
        return self if route == self.here else replace(self, stack=(*self.stack, route))

    def home(self) -> Trail:
        """The room's chat, out of any thread; the peek stays as it is."""
        return replace(self, stack=self.stack[:1])

    def back(self) -> Trail:
        """One step back; the room's chat is as far back as it goes."""
        return replace(self, stack=self.stack[:-1]) if len(self.stack) > 1 else self

    def toggle(self, peek: Peek) -> Trail:
        """Open ``peek``, or close it if it's the one open."""
        return replace(self, peek=None if self.peek is peek else peek, pages=(), watching=None)

    def closed(self) -> Trail:
        return replace(self, peek=None, pages=(), watching=None, unfolded=frozenset())

    def watch(self, handle: Handle) -> Trail:
        """``handle``'s terminal, in the agents peek."""
        return replace(self, peek=Peek.AGENTS, pages=(), watching=handle)

    @property
    def page(self) -> MemoryKey | None:
        """The memory shown in the peek, if a page is open."""
        return self.pages[-1] if self.peek is Peek.MEMORY and self.pages else None

    def reading(self, key: MemoryKey) -> Trail:
        """Open ``key``'s page in the peek, after the pages already open
        there; opening the page you're on changes nothing."""
        if self.page == key:
            return self
        pages = self.pages if self.peek is Peek.MEMORY else ()
        return replace(
            self, peek=Peek.MEMORY, pages=(*pages, key), watching=None, unfolded=frozenset()
        )

    def unfolding(self, block: str) -> Trail:
        """Unfold ``block`` on the page shown, or fold it again."""
        return replace(self, unfolded=self.unfolded ^ {block})

    def page_back(self) -> Trail:
        """Back a page in the peek, or from a terminal to who's here; from
        the first page, the peek closes."""
        if self.peek is Peek.MEMORY and len(self.pages) > 1:
            return replace(self, pages=self.pages[:-1], unfolded=frozenset())
        if self.peek is Peek.AGENTS and self.watching is not None:
            return replace(self, watching=None)
        return self.closed()
