# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where the person is, and where esc takes them back to.

A :class:`Route` is one view: the room's chat, or one of its threads. The
:class:`Trail` is the stack of them, so esc goes back the way they came and
switching room starts a fresh one.
"""

from __future__ import annotations

from dataclasses import dataclass

from mycelium.tui.state.model import Episode, RoomName


@dataclass(frozen=True)
class RoomRoute:
    room: RoomName


@dataclass(frozen=True)
class ThreadRoute:
    room: RoomName
    episode: Episode


Route = RoomRoute | ThreadRoute


@dataclass(frozen=True)
class Trail:
    stack: tuple[Route, ...]

    @classmethod
    def at(cls, room: RoomName) -> Trail:
        return cls((RoomRoute(room),))

    @property
    def here(self) -> Route:
        return self.stack[-1]

    @property
    def room(self) -> RoomName:
        return self.stack[0].room

    def to(self, route: Route) -> Trail:
        """Go to ``route``. Going where you already are changes nothing."""
        return self if route == self.here else Trail((*self.stack, route))

    def back(self) -> Trail:
        """One step back; the room's chat is as far back as it goes."""
        return Trail(self.stack[:-1]) if len(self.stack) > 1 else self
