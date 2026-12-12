# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The peek's cursor is the row it's on, not a place on the screen."""

from __future__ import annotations

from textual import on
from textual.app import App, ComposeResult
from textual.message import Message

from mycelium.tui.render.peek import Line
from mycelium.tui.state.model import Episode, MemoryKey
from mycelium.tui.ui import intents
from mycelium.tui.ui.widgets.peek import Peek


def row(key: str) -> Line:
    return Line(key, key=key)


HEADING = Line("Waiting on you", selectable=False)


class Holder(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.heard: list[Message] = []

    def compose(self) -> ComposeResult:
        yield Peek()

    @on(intents.OpenMemory)
    @on(intents.OpenThread)
    @on(intents.LinkInDraft)
    def hear(self, intent: Message) -> None:
        self.heard.append(intent)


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


async def test_enter_opens_a_link_or_a_thread_and_the_bracket_links_the_row() -> None:
    goal, task = MemoryKey("context/goal"), MemoryKey("work/ship")
    app = Holder()
    async with app.run_test() as pilot:
        peek = app.query_one(Peek)
        peek.show(
            "Memory",
            [
                Line("goal", key="goal", memory=goal, names=goal),
                Line("ship", Episode("e1"), key="ship", names=task),
                Line("gone", key="gone"),
            ],
        )
        peek.focus()
        await pilot.press("enter", "left_square_bracket", "down", "enter", "left_square_bracket")
        await pilot.press("down", "enter", "left_square_bracket")
        await pilot.pause()
        said = [
            (type(m).__name__, getattr(m, "key", None) or getattr(m, "episode", None))
            for m in app.heard
        ]
        assert said == [
            ("OpenMemory", goal),
            ("LinkInDraft", goal),
            ("OpenThread", "e1"),
            ("LinkInDraft", task),
        ]
