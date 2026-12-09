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

from mycelium.tui.state.model import Episode, RoomName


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


@dataclass(frozen=True)
class Trail:
    stack: tuple[Route, ...]
    peek: Peek | None = None

    @classmethod
    def at(cls, room: RoomName, *, peek: Peek | None = None) -> Trail:
        """A fresh trail in ``room``'s chat, with ``peek`` open beside it."""
        return cls((RoomRoute(room),), peek)

    @property
    def here(self) -> Route:
        return self.stack[-1]

    @property
    def room(self) -> RoomName:
        return self.stack[0].room

    def to(self, route: Route) -> Trail:
        """Go to ``route``. Going where you already are changes nothing."""
        return self if route == self.here else replace(self, stack=(*self.stack, route))

    def back(self) -> Trail:
        """One step back; the room's chat is as far back as it goes."""
        return replace(self, stack=self.stack[:-1]) if len(self.stack) > 1 else self

    def toggle(self, peek: Peek) -> Trail:
        """Open ``peek``, or close it if it's the one open."""
        return replace(self, peek=None if self.peek is peek else peek)

    def closed(self) -> Trail:
        return replace(self, peek=None)
