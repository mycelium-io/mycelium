# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The line over the composer while someone works; what it says is
:mod:`...render.working`'s. It steps its own spore and sweep while it shows,
and stops when nobody's working. A click on another thread's row opens it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.widgets import Static

from mycelium.tui.render.working import FRAME_MS, lines
from mycelium.tui.state.working import Working
from mycelium.tui.ui import intents

if TYPE_CHECKING:
    from textual import events
    from textual.timer import Timer

    from mycelium.tui.render.palette import Palette


class WorkingLine(Static):
    def __init__(self, *, id: str | None = None) -> None:  # noqa: A002 - Textual's name
        super().__init__(id=id, markup=False)
        self.display = False
        self.working = Working()
        self.palette: Palette | None = None
        #: Frames stepped since it last showed.
        self.step = 0
        #: Held on this frame rather than moving, for a screenshot.
        self.held: int | None = None
        self.timer: Timer | None = None

    def show(self, working: Working, palette: Palette) -> None:
        self.working, self.palette = working, palette
        self.display = bool(working)
        if working and self.timer is None and self.held is None:
            self.timer = self.set_interval(FRAME_MS / 1000, self._tick)
        elif not working and self.timer is not None:
            self.timer.stop()
            self.timer, self.step = None, 0
        self._paint()

    def hold(self, step: int) -> None:
        """Stop on frame ``step``."""
        self.held = step
        if self.timer is not None:
            self.timer.stop()
            self.timer = None
        self._paint()

    def _tick(self) -> None:
        self.step += 1
        self._paint()

    def _paint(self) -> None:
        if self.palette is not None:
            self.update(
                lines(self.working, self.held if self.held is not None else self.step, self.palette)
            )

    def on_click(self, event: events.Click) -> None:
        """The first row is those working here; each after it is a thread."""
        row = event.y - (1 if self.working.here else 0)
        if 0 <= row < len(self.working.elsewhere):
            there = self.working.elsewhere[row]
            if there.episode is None:
                self.post_message(intents.GoBack())
            else:
                self.post_message(intents.OpenThread(there.episode))
