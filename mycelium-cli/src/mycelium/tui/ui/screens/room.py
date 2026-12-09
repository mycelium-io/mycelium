# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A room's window: the status line, the chat, a problem if there is one, and
the composer. It draws what the app hands it and holds no room state."""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.screen import Screen
from textual.widgets import Static

from mycelium.tui.ui.widgets.composer import Composer
from mycelium.tui.ui.widgets.status import Status
from mycelium.tui.ui.widgets.timeline import Timeline

if TYPE_CHECKING:
    from collections.abc import Sequence

    from textual.app import ComposeResult

    from mycelium.tui.render.rows import Look
    from mycelium.tui.render.status import Here
    from mycelium.tui.state.timeline import Row


class RoomScreen(Screen[None]):
    def compose(self) -> ComposeResult:
        yield Status(id="status")
        yield Timeline(id="timeline")
        yield Static(id="problem")
        yield Composer(id="composer")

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
    ) -> None:
        self.query_one(Status).show(here, look.palette)
        self.timeline.show(rows, look, note)
        shown = self.query_one("#problem", Static)
        shown.update(problem or "")
        shown.display = bool(problem)

    def on_resize(self) -> None:
        self.composer.fit(self.size.height)
