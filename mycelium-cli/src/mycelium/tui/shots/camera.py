# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Running a scene and saving its screen."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import httpx
from textual.widgets import Input, TextArea

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data.session import Session
from mycelium.tui.shots.panes import StandIn
from mycelium.tui.state.model import Handle

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from textual.pilot import Pilot

    from mycelium.tui.shots.scenes import Scene

#: Who the scenes write as: the person in the mock's coffee-shop rooms.
PERSON = Handle("operator")
#: The time the scenes run at, so who's working reads the same every run.
NOW = datetime(2026, 8, 28, 18, 0, tzinfo=UTC)


def client(hub: str, transport: httpx.BaseTransport):  # noqa: ANN201 - the generated Client
    """The typed client the TUI reads with, over ``transport``."""
    from mycelium_backend_client import Client

    return Client(base_url=hub, httpx_args={"transport": transport})


#: The person's ``[links]`` in a shot: made up, never this machine's config.
ADDRESSES = {"tracker": "https://tracker.example.com/issue/{id}"}


async def shoot(scene: Scene, session: Session, out: Path) -> Path:
    """Run ``scene`` and save its screen as ``out/<name>.svg``."""
    app = MyceliumApp(
        session,
        scene.room,
        dark=scene.dark,
        clock=lambda: NOW,
        panes=StandIn(),
        addresses=lambda: ADDRESSES,
    )
    async with app.run_test(size=scene.size) as pilot:
        await until(pilot, lambda: app.ready)
        await pilot.pause()
        for step in scene.steps:
            await step(app, pilot)
            await app.workers.wait_for_complete()
            await pilot.pause()
        steady(app)
        await pilot.pause(0.1)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{scene.name}.svg"
        path.write_text(app.export_screenshot(title=f"mycelium tui · {scene.name}"), "utf-8")
    return path


def steady(app: MyceliumApp) -> None:
    """Stop every text cursor on screen blinking, so it's drawn the same in
    every shot: a blinking one is caught on or off by the clock, and the same
    scene looked different from run to run."""
    for field in app.screen.query("TextArea, Input"):
        if isinstance(field, TextArea | Input):
            field.cursor_blink = False
            # Caught mid-blink, a text area marks its cursor shown but keeps
            # the line it drew without one: its line cache doesn't key on the
            # cursor once blinking is off. A style update empties that cache.
            field.notify_style_update()
            field.refresh()


def session(hub: str, transport: httpx.BaseTransport) -> Session:
    return Session(client(hub, transport), PERSON, clock=lambda: NOW)


async def until(pilot: Pilot, ready: Callable[[], bool], *, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > deadline:
            msg = "the TUI didn't get there in time"
            raise TimeoutError(msg)
        await pilot.pause(0.05)


def utc_clock() -> None:
    """Show times in UTC, so a shot reads the same on every machine."""
    os.environ["TZ"] = "UTC"
    if hasattr(time, "tzset"):
        time.tzset()
