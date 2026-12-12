# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The opening, over a room while it's read: the band of light crosses the
"m" (:mod:`...state.sweep`) once, and while the room still isn't read it
glints across the lit logo again; once it is, the settled logo shows for a
frame and it's gone. Any key ends it at once, and goes no further: it's not
typed into the draft."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual import events
from textual.containers import Center, Middle
from textual.screen import ModalScreen
from textual.widgets import Static

from mycelium.tui.render.sweep import drawn
from mycelium.tui.state.sweep import FRAME_MS

if TYPE_CHECKING:
    from collections.abc import Callable

    from textual.app import ComposeResult
    from textual.timer import Timer

    from mycelium.tui.state.sweep import Frame


class SweepScreen(ModalScreen[None]):
    def __init__(
        self,
        frames: list[Frame],
        *,
        held: int | None = None,
        glints: list[Frame] | None = None,
        read: Callable[[], bool] | None = None,
    ) -> None:
        """``held`` keeps it on that frame, for a shot. ``read`` says whether
        the room has been read; until it has, ``glints`` play over and over
        after ``frames``. Each list ends on the settled logo."""
        super().__init__()
        self.frames = frames
        self.glints = glints or []
        self.read = read or (lambda: True)
        self.at = held if held is not None else 0
        self.held = held is not None
        self.timer: Timer | None = None

    def compose(self) -> ComposeResult:
        with Middle(), Center():
            yield Static(drawn(self.frames[self.at]), id="art")

    def on_mount(self) -> None:
        if not self.held:
            self.timer = self.set_interval(FRAME_MS / 1000, self.step)

    def step(self) -> None:
        last = len(self.frames) - 1
        if self.at >= last:
            if self.read() or not self.glints:
                self.done()
                return
            # Still reading: another glint across the lit logo.
            self.frames, self.at = self.glints, 0
        elif self.frames is self.glints and self.read():
            # Read mid-glint: straight to the settled logo, and then gone.
            self.at = last
        else:
            self.at += 1
        self.query_one("#art", Static).update(drawn(self.frames[self.at]))

    def on_key(self, event: events.Key) -> None:
        event.stop()
        event.prevent_default()
        self.done()

    def done(self) -> None:
        if self.timer is not None:
            self.timer.stop()
            self.timer = None
        if self.is_current:
            self.dismiss()
