# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""How often the board is read: only while it's open, and at most once a tick
however busy the room is. Closed, only what waits on you is read, for the
status line's count."""

from __future__ import annotations

from typing import Any

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state import events as ev
from mycelium.tui.state.board import Board
from mycelium.tui.state.model import Handle, RoomSettings
from tests.tui.conftest import ROOM, T0, ping


class Counting:
    """A session that answers from nothing and counts what it was asked."""

    def __init__(self) -> None:
        self.handle = Handle("sam")
        self.asked: list[str] = []

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), (), (), (), RoomSettings(), ())

    def board(self, room: Any) -> ev.BoardLoaded:  # noqa: ANN401
        self.asked.append("board")
        return ev.BoardLoaded(room, Board(), ())

    def waiting(self, room: Any) -> ev.WaitingLoaded:  # noqa: ANN401
        self.asked.append("waiting")
        return ev.WaitingLoaded(room, ())


async def busy(app: MyceliumApp, pilot: Any, session: Counting) -> list[str]:  # noqa: ANN401
    """Five threads move, then a tick: what the session was asked."""
    session.asked.clear()
    for i in range(5):
        app.heard(ROOM, ev.Arrived(ping(f"p{i}", i, "urn:mycelium:episode:acme:t", None)))
    assert session.asked == []  # nothing read per message
    app.tick()
    await app.workers.wait_for_complete()
    await pilot.pause()
    return list(session.asked)


async def test_closed_it_reads_only_whats_waiting_once_a_tick() -> None:
    session = Counting()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        assert await busy(app, pilot, session) == ["waiting"]
        app.tick()  # nothing moved since
        await app.workers.wait_for_complete()
        assert session.asked == ["waiting"]


async def test_open_it_reads_the_board_when_opened_and_once_a_tick() -> None:
    session = Counting()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+x", "b")
        await app.workers.wait_for_complete()
        assert session.asked == ["board"]
        assert await busy(app, pilot, session) == ["board"]
