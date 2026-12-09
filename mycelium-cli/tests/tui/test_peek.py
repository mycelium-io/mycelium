# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The peek's cursor is the row it's on, not a place on the screen."""

from __future__ import annotations

from textual.app import App, ComposeResult

from mycelium.tui.render.board import Line
from mycelium.tui.ui.widgets.peek import Peek


def row(key: str) -> Line:
    return Line(key, key=key)


HEADING = Line("Waiting on you", selectable=False)


class Holder(App[None]):
    def compose(self) -> ComposeResult:
        yield Peek()


async def test_the_cursor_stays_on_its_task_when_a_row_lands_above() -> None:
    app = Holder()
    async with app.run_test() as pilot:
        peek = app.query_one(Peek)
        peek.show("Board", [HEADING, row("a"), row("b"), row("c")])
        peek.focus()
        await pilot.pause()
        await pilot.press("down")
        assert peek.chosen == "b"
        peek.show("Board", [HEADING, row("new"), row("a"), row("b"), row("c")])
        await pilot.pause()
        assert peek.chosen == "b"
        assert [v.has_class("-cursor") for v in peek.views] == [False, False, False, True, False]


async def test_a_gone_row_leaves_the_cursor_nearby_and_keys_pressed_as_rows_come_hold() -> None:
    app = Holder()
    async with app.run_test() as pilot:
        peek = app.query_one(Peek)
        peek.focus()
        peek.show("Board", [Line("loading…", selectable=False)])
        await pilot.pause()
        assert peek.cursor is None
        # The rows come, and a key is pressed before the next refresh.
        peek.show("Board", [HEADING, row("a"), row("b"), row("c")])
        await pilot.press("down", "down")
        await pilot.pause()
        assert peek.chosen == "c"
        peek.show("Board", [HEADING, row("a"), row("b")])
        await pilot.pause()
        assert peek.chosen == "b"
