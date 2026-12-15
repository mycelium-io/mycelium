# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The opening sweep across the glass "m": the baked art, each frame's
colors, where it plays, that it covers a room being read (at the start and
on a switch) and goes once it's read, and never takes a key."""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import art
from mycelium.tui.state import events as ev
from mycelium.tui.state import sweep
from mycelium.tui.state.model import RoomSettings
from mycelium.tui.state.sweep import HIGHLIGHT, UNLIT, Opening, frames, glints, plays, settled
from mycelium.tui.ui.screens.sweep import SweepScreen
from tests.tui.conftest import ROOM, T0

COLOR = {"COLORTERM": "truecolor"}


def test_the_baked_art_has_a_color_for_every_cell_drawn() -> None:
    glyph = art.m()
    assert glyph.size == (54, 24)
    for chars, colors in zip(glyph.rows, glyph.colors, strict=True):
        assert len(chars) == len(colors) == 54
        for char, color in zip(chars, colors, strict=True):
            assert (char == " ") == (color is None)


def test_the_band_crosses_then_every_cell_is_its_own_color() -> None:
    glyph = art.m()
    shown = frames(glyph)
    assert len(shown) == sweep.FRAMES + 1
    assert len(shown) * sweep.FRAME_MS <= 400  # noqa: PLR2004 - never more than about 0.4 s
    # The last cell drawn, bottom right, is still unlit in the first frame:
    # nearer the icon plate's indigo than its own color.
    at = max(i for i, c in enumerate(glyph.colors[-1]) if c is not None)
    lit, own = shown[0][-1][at].color, glyph.colors[-1][at]
    assert lit is not None
    assert own is not None
    assert _distance(lit, UNLIT) < _distance(lit, own)
    # Settled, each cell is the glyph's own color.
    for row, own in zip(settled(glyph), glyph.colors, strict=True):
        assert [c.color for c in row] == list(own)
    # Somewhere mid-sweep the band is near white.
    middle = shown[sweep.FRAMES // 2]
    assert any(c.color and sum(c.color) > sum(HIGHLIGHT) - 30 for row in middle for c in row)  # noqa: PLR2004


def test_a_glint_crosses_the_logo_already_lit() -> None:
    glyph = art.m()
    shown = glints(glyph)
    assert len(shown) == sweep.FRAMES + 1
    assert shown[-1] == settled(glyph)
    # The last cell, bottom right, which the band hasn't reached in the first
    # frame, is its own color there, not the unlit indigo.
    at = max(i for i, c in enumerate(glyph.colors[-1]) if c is not None)
    assert shown[0][-1][at].color == glyph.colors[-1][at]
    middle = shown[sweep.FRAMES // 2]
    assert any(c.color and sum(c.color) > sum(HIGHLIGHT) - 30 for row in middle for c in row)  # noqa: PLR2004


def _distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return sum(abs(x - y) for x, y in zip(a, b, strict=True))


@pytest.mark.parametrize(
    ("env", "size", "played"),
    [
        (COLOR, (120, 36), True),
        ({"COLORTERM": "24bit"}, (120, 36), True),
        ({**COLOR, "NO_COLOR": "1"}, (120, 36), False),
        ({**COLOR, "NO_COLOR": ""}, (120, 36), True),
        ({}, (120, 36), False),
        ({"COLORTERM": "yes"}, (120, 36), False),
        ({**COLOR, "TERM": "dumb"}, (120, 36), False),
        (COLOR, (61, 36), False),
        (COLOR, (62, 28), True),
        (COLOR, (120, 27), False),
    ],
)
def test_it_plays_only_where_it_can_be_seen_as_meant(
    env: dict[str, str], size: tuple[int, int], played: bool
) -> None:
    assert plays(env, size, art.m()) is played


class Room:
    handle = None

    def __init__(self) -> None:
        self.loaded = 0.0

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        self.loaded = time.monotonic()
        return ev.Loaded(room, (), (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None


async def test_it_plays_over_the_room_being_read_and_ends_on_its_own(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COLORTERM", "truecolor")
    monkeypatch.delenv("NO_COLOR", raising=False)
    ended: list[tuple[float, int]] = []
    done = SweepScreen.done

    def ending(screen: SweepScreen) -> None:
        ended.append((time.monotonic(), screen.at))
        done(screen)

    monkeypatch.setattr(SweepScreen, "done", ending)
    session = Room()
    started = time.monotonic()
    app = MyceliumApp(session, ROOM, clock=lambda: T0, opening=Opening())  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        await _until(pilot, lambda: ended)
        await pilot.pause()
        [(at, frame)] = ended
        # Every frame shown, then gone, the room read meanwhile, not after.
        assert frame == sweep.FRAMES
        assert not isinstance(app.screen, SweepScreen)
        assert app.ready
        assert session.loaded < at
        assert at - started < 2.0  # noqa: PLR2004 - its 0.4 s, with room for a slow runner
        assert app.window.composer.draft.has_focus


async def test_any_key_ends_it_and_isnt_typed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLORTERM", "truecolor")
    monkeypatch.delenv("NO_COLOR", raising=False)
    # Slowed, so it's still playing when the key comes.
    monkeypatch.setattr("mycelium.tui.ui.screens.sweep.FRAME_MS", 2000)
    app = MyceliumApp(Room(), ROOM, clock=lambda: T0, opening=Opening())  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert isinstance(app.screen, SweepScreen)
        await pilot.press("x")
        await pilot.pause()
        assert not isinstance(app.screen, SweepScreen)
        assert app.window.composer.draft.text == ""


async def test_it_doesnt_play_without_24_bit_color_or_unless_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("COLORTERM", raising=False)
    app = MyceliumApp(Room(), ROOM, clock=lambda: T0, opening=Opening())  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert not isinstance(app.screen, SweepScreen)
    monkeypatch.setenv("COLORTERM", "truecolor")
    app = MyceliumApp(Room(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        await pilot.pause()
        assert not isinstance(app.screen, SweepScreen)


class SlowRoom(Room):
    """A room whose read waits until the test lets it through."""

    def __init__(self) -> None:
        super().__init__()
        self.let_through = threading.Event()

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        self.let_through.wait(30)
        return super().load(room)


async def _until(pilot: Any, done: Any, seconds: float = 3.0) -> None:  # noqa: ANN401
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        await pilot.pause(0.02)


async def test_it_keeps_playing_until_the_room_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLORTERM", "truecolor")
    monkeypatch.delenv("NO_COLOR", raising=False)
    session = SlowRoom()
    steps: list[int] = []
    step = SweepScreen.step

    def counting(screen: SweepScreen) -> None:
        steps.append(screen.at)
        step(screen)

    monkeypatch.setattr(SweepScreen, "step", counting)
    app = MyceliumApp(session, ROOM, clock=lambda: T0, opening=Opening())  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        # Counted in frames, not seconds, so a slow runner can't end the
        # wait early: the first pass and a whole glint after it, and with
        # the room still being read it's glinting again.
        await _until(pilot, lambda: len(steps) > 2 * (sweep.FRAMES + 1), seconds=10)
        assert len(steps) > 2 * (sweep.FRAMES + 1)
        assert isinstance(app.screen, SweepScreen)
        assert app.screen.frames is app.screen.glints
        assert not app.ready
        session.let_through.set()
        await _until(pilot, lambda: not isinstance(app.screen, SweepScreen))
        assert not isinstance(app.screen, SweepScreen)
        assert app.ready


async def test_switching_room_plays_it_again_while_that_room_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("COLORTERM", "truecolor")
    monkeypatch.delenv("NO_COLOR", raising=False)
    session = SlowRoom()
    session.let_through.set()
    app = MyceliumApp(session, ROOM, clock=lambda: T0, opening=Opening())  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        await _until(pilot, lambda: app.ready and not isinstance(app.screen, SweepScreen))
        session.let_through.clear()
        app.switch_to("elsewhere")
        await pilot.pause(0.6)
        assert isinstance(app.screen, SweepScreen)
        assert not app.ready
        session.let_through.set()
        await _until(pilot, lambda: not isinstance(app.screen, SweepScreen))
        assert not isinstance(app.screen, SweepScreen)
        assert app.state.room == "elsewhere"
        assert app.ready
        assert app.window.composer.draft.has_focus


async def test_once_read_mid_glint_it_settles_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLORTERM", "truecolor")
    monkeypatch.delenv("NO_COLOR", raising=False)
    session = SlowRoom()
    after_read: list[int] = []
    step = SweepScreen.step

    def counting(screen: SweepScreen) -> None:
        if app.ready:
            after_read.append(screen.at)
        step(screen)

    monkeypatch.setattr(SweepScreen, "step", counting)
    app = MyceliumApp(session, ROOM, clock=lambda: T0, opening=Opening())  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(120, 36)) as pilot:
        await _until(
            pilot,
            lambda: isinstance(app.screen, SweepScreen) and app.screen.frames is app.screen.glints,
        )
        session.let_through.set()
        await _until(pilot, lambda: not isinstance(app.screen, SweepScreen))
        # Early in a glint when read: the settled logo next, then gone, not
        # the rest of the glint first.
        assert len(after_read) <= 2  # noqa: PLR2004
