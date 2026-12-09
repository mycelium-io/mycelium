# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Each scene (``mycelium.tui.shots``) against its saved screen.

The scenes run on a recording of the app's mock hub (``mock-hub.json``), so
these need no server. When a change to how the TUI looks is meant, save the
new screens and look at them before committing:

    MYCELIUM_TUI_SNAPSHOTS=update uv run pytest tests/tui/test_snapshots.py

To refresh the recording after the mock changes: ``pnpm tui:shots --record``.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

from mycelium.tui.shots import camera
from mycelium.tui.shots.recorded import Replay
from mycelium.tui.shots.scenes import SCENES, Scene

HERE = Path(__file__).parent
SAVED = HERE / "snapshots"
UPDATE = os.environ.get("MYCELIUM_TUI_SNAPSHOTS") == "update"


@pytest.mark.parametrize("scene", SCENES, ids=lambda s: s.name)
def test_scene_looks_as_saved(scene: Scene, tmp_path: Path) -> None:
    camera.utc_clock()
    session = camera.session("http://recorded", Replay.load(HERE / "mock-hub.json"))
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
