# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Each scene (``mycelium.tui.shots``) against its saved screen.

The scenes run on a recording of the app's mock hub (``recorded/``: each
room's opening, with each scene's own reads on top, :mod:`mycelium.tui.shots.recorded`),
so these need no server. When a change to how the TUI looks is meant, save the
new screens and look at them before committing:

    MYCELIUM_TUI_SNAPSHOTS=update uv run pytest tests/tui/test_snapshots.py

To refresh the recording after the mock changes: ``pnpm tui:shots --record``.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import pytest

from mycelium.tui.app import MyceliumApp
from mycelium.tui.shots import camera
from mycelium.tui.shots.panes import StandIn
from mycelium.tui.shots.recorded import Replay, read_id
from mycelium.tui.shots.scenes import ROOMS, SCENES, Scene
from mycelium.tui.state.model import RoomName

HERE = Path(__file__).parent
SAVED = HERE / "snapshots"
RECORDED = HERE / "recorded"


def replaying(scene: Scene) -> Replay:
    return Replay.for_scene(RECORDED, scene.room, scene.name)


UPDATE = os.environ.get("MYCELIUM_TUI_SNAPSHOTS") == "update"


@pytest.mark.parametrize("scene", SCENES, ids=lambda s: s.name)
def test_scene_looks_as_saved(scene: Scene, tmp_path: Path) -> None:
    camera.utc_clock()
    session = camera.session("http://recorded", replaying(scene))
    shot = asyncio.run(camera.shoot(scene, session, tmp_path)).read_text("utf-8")
    saved = SAVED / f"{scene.name}.svg"
    if UPDATE:
        SAVED.mkdir(exist_ok=True)
        saved.write_text(shot, "utf-8")
        return
    assert saved.exists(), (
        f"no saved screen for {scene.name}: run with MYCELIUM_TUI_SNAPSHOTS=update"
    )
    assert shot == saved.read_text("utf-8"), (
        f"{scene.name} looks different: run with MYCELIUM_TUI_SNAPSHOTS=update and look at the diff"
    )


#: The draft's cursor in the room's first scene: column 4 of its last line,
#: and its colour while it's drawn.
DRAFT_CURSOR, CURSOR_COLOUR = 'x="48.8" y="831.1"', "#6ee7ff"


def cursor_shown(svg: str) -> bool:
    cell = svg.split(DRAFT_CURSOR, 1)[0].rsplit("<rect", 1)[1]
    return f'fill="{CURSOR_COLOUR}"' in cell


def test_a_cursor_caught_mid_blink_is_drawn_steady() -> None:
    """A text cursor blinks twice a second, so a shot taken a moment later
    caught it off and the same scene looked different (``stream-to-thread``
    on CI). The camera stops it blinking and draws it again, so it shows."""

    async def shots() -> tuple[str, str]:
        session = camera.session(
            "http://recorded", Replay.for_scene(RECORDED, RoomName("dependencies"))
        )
        app = MyceliumApp(session, RoomName("dependencies"), clock=lambda: camera.NOW, panes=StandIn())
        async with app.run_test(size=(120, 36)) as pilot:
            await camera.until(pilot, lambda: app.ready)
            draft = app.window.composer.draft
            await camera.until(pilot, lambda: not draft._cursor_visible)  # noqa: SLF001 - the blink's own state
            await pilot.pause()
            off = app.export_screenshot()
            camera.steady(app)
            await pilot.pause(0.1)
            return off, app.export_screenshot()

    off, steadied = asyncio.run(shots())
    assert not cursor_shown(off)
    assert cursor_shown(steadied)


@pytest.mark.parametrize("name", ["palette-to-threads", "agents-unregister", "stream-to-thread"])
def test_a_scene_started_with_the_cursor_off_looks_as_saved(name: str, tmp_path: Path) -> None:
    """The draft's cursor caught off when a picker or a question opens over
    it stays off under it (``palette-to-threads`` on CI). The camera draws
    every screen's cursor steady, so the scene looks as saved either way."""
    scene = next(s for s in SCENES if s.name == name)
    session = camera.session("http://recorded", replaying(scene))
    shot = asyncio.run(camera.shoot(scene, session, tmp_path, cursor_off=True)).read_text("utf-8")
    saved = (HERE / "snapshots" / f"{name}.svg").read_text("utf-8")
    assert camera.plain(shot) == camera.plain(saved)


def test_each_scene_and_room_has_its_recording_and_nothing_else_does() -> None:
    """Recorded with the scenes, so a scene added, renamed or removed without
    recording again fails here by name, not as a 404 deep in a shot."""
    rooms = {p.stem for p in (RECORDED / "rooms").glob("*.json")}
    scenes = {p.stem for p in (RECORDED / "scenes").glob("*.json")}
    assert rooms == set(ROOMS)
    assert scenes == {s.name for s in SCENES}
    # Every answer a scene names is kept, under the name of what it holds, and
    # no answer is kept that no scene reads.
    named = {
        i
        for p in (RECORDED / "scenes").glob("*.json")
        for i in json.loads(p.read_text("utf-8")).values()
    }
    reads = {p.stem: json.loads(p.read_text("utf-8")) for p in (RECORDED / "reads").glob("*.json")}
    assert set(reads) == named
    assert all(read_id(answer) == i for i, answer in reads.items())
