# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The opening, over the room while it's first read: the band of light
crosses the "m" (:mod:`...state.sweep`), the settled logo shows for a frame,
and it's gone, whether or not the room has been read yet. Any key ends it
at once, and goes no further: it's not typed into the draft."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual import events
from textual.containers import Center, Middle
from textual.screen import ModalScreen
from textual.widgets import Static

from mycelium.tui.render.sweep import drawn
from mycelium.tui.state.sweep import FRAME_MS

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.timer import Timer

    from mycelium.tui.state.sweep import Frame


class SweepScreen(ModalScreen[None]):
    def __init__(self, frames: list[Frame], *, held: int | None = None) -> None:
        """``held`` keeps it on that frame, for a shot."""
        super().__init__()
        self.frames = frames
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
        self.at += 1
        if self.at >= len(self.frames):
            self.done()
            return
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
