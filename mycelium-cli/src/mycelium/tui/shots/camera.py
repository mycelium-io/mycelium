# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Running a scene and saving its screen."""

from __future__ import annotations

import os
import re
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import httpx
from textual.widgets import Input, TextArea

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data.session import Session
from mycelium.tui.shots.panes import StandIn
from mycelium.tui.state.model import Handle
from mycelium.tui.state.sweep import Opening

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


async def shoot(scene: Scene, session: Session, out: Path, *, cursor_off: bool = False) -> Path:
    """Run ``scene`` and save its screen as ``out/<name>.svg``. With
    ``cursor_off``, the scene starts once the draft's cursor has blinked off,
    as it can on a slow runner: a picker opened then freezes it off, since a
    screen under another doesn't blink. The shot must come out the same."""
    app = MyceliumApp(
        session,
        scene.room,
        dark=scene.dark,
        clock=lambda: NOW,
        panes=StandIn(),
        addresses=lambda: ADDRESSES,
        opening=None if scene.opening is None else Opening(held=scene.opening),
    )
    async with app.run_test(size=scene.size) as pilot:
        await until(pilot, lambda: app.ready)
        await pilot.pause()
        if cursor_off:
            draft = app.window.composer.draft
            await until(pilot, lambda: not draft._cursor_visible)  # noqa: SLF001 - the blink's own state
        for step in scene.steps:
            await step(app, pilot)
            await app.workers.wait_for_complete()
            await pilot.pause()
        steady(app)
        shot = await settled(app, pilot, title=f"mycelium tui · {scene.name}")
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{scene.name}.svg"
        path.write_text(shot, "utf-8")
    return path


#: How often the screen is looked at while it settles, how many looks in a
#: row must agree, and how long it may take.
SETTLE_LOOK_S = 0.1
SETTLE_LOOKS = 3
SETTLE_S = 5.0


async def settled(app: MyceliumApp, pilot: Pilot, *, title: str) -> str:
    """The screen once it has stopped changing: the same in
    :data:`SETTLE_LOOKS` looks in a row. A scene whose last read, timer or
    redraw lands a moment late is shot after it lands, not before, so a slow
    runner draws what a fast one does. One that never settles is an error,
    not a snapshot."""
    deadline = time.monotonic() + SETTLE_S
    shot, last, same = "", None, 0
    while same < SETTLE_LOOKS:
        await pilot.pause(SETTLE_LOOK_S)
        shot = app.export_screenshot(title=title)
        look = plain(shot)
        same = same + 1 if look == last else 1
        last = look
        if time.monotonic() > deadline:
            msg = f"{title} kept changing for {SETTLE_S:.0f}s, so it has no one look to save"
            raise TimeoutError(msg)
    # The last look itself, not a fresh one: nothing can change in between.
    return shot


def steady(app: MyceliumApp) -> None:
    """Stop every text cursor blinking, so it's drawn the same in every shot:
    a blinking one is caught on or off by the clock, and the same scene looked
    different from run to run. Every screen's, not only the top one: the
    draft under an open picker shows through it, dimmed."""
    fields = [f for screen in app.screen_stack for f in screen.query("TextArea, Input")]
    for field in fields:
        if isinstance(field, TextArea | Input):
            field.cursor_blink = False
            # Caught mid-blink, a text area marks its cursor shown but keeps
            # the line it drew without one: its line cache doesn't key on the
            # cursor once blinking is off. A style update empties that cache.
            field.notify_style_update()
            field.refresh()


def plain(svg: str) -> str:
    """A shot without the ids Rich makes up for each export."""
    return re.sub(r"terminal-\d+", "terminal", svg)


def session(hub: str, transport: httpx.BaseTransport) -> Session:
    # This machine's runner is never read: a shot's machines are the hub's alone.
    return Session(client(hub, transport), PERSON, clock=lambda: NOW, here=lambda: None)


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
