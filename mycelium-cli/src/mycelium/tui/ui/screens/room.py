# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A room's window: the status line, the chat, a problem if there is one, and
the composer, with a peek beside them when one is open. It draws what the app
hands it and holds no room state."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.containers import Horizontal, Vertical
from textual.screen import Screen
from textual.widgets import Static

from mycelium.tui.ui.widgets.composer import Composer
from mycelium.tui.ui.widgets.peek import Peek
from mycelium.tui.ui.widgets.status import Status
from mycelium.tui.ui.widgets.timeline import Timeline

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.app import ComposeResult

    from mycelium.tui.render.peek import Line
    from mycelium.tui.render.rows import Look
    from mycelium.tui.render.status import Here
    from mycelium.tui.state.timeline import Row


class RoomScreen(Screen[None]):
    def compose(self) -> ComposeResult:
        yield Status(id="status")
        with Horizontal(id="body"):
            with Vertical(id="chat"):
                yield Timeline(id="timeline")
                yield Static(id="problem", markup=False)
                yield Static(id="told", markup=False)
                yield Composer(id="composer")
            yield Peek(id="peek")

    @property
    def timeline(self) -> Timeline:
        return self.query_one(Timeline)

    @property
    def composer(self) -> Composer:
        return self.query_one(Composer)

    def draw(  # noqa: PLR0913 - what one frame of the window is made of
        self,
        rows: Sequence[Row],
        look: Look,
        here: Here,
        *,
        note: str = "",
        problem: str | None = None,
        told: str | None = None,
        peek: tuple[str, Sequence[Line], bool] | None = None,
    ) -> None:
        """Draw one frame. ``peek`` is the open peek's title, its lines, and
        whether its newest line is the last (the stream's is)."""
        self.query_one(Status).show(here, look.palette)
        self.timeline.show(rows, look, note)
        shown = self.query_one("#problem", Static)
        shown.update(problem or "")
        shown.display = bool(problem)
        quiet = self.query_one("#told", Static)
        quiet.update(told or "")
        quiet.display = bool(told) and not problem
        side = self.peek
        side.display = peek is not None
        if peek is not None:
            title, lines, newest_last = peek
            side.show(title, lines, newest_last=newest_last)

    @property
    def peek(self) -> Peek:
        return self.query_one(Peek)

    def on_resize(self) -> None:
        self.composer.fit(self.size.height)
