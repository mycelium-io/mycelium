# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Up from the draft goes up into the chat, as a shell's up goes back
through what came before, and down past the last message comes back to
writing. Up inside a draft of several lines still moves within it."""

from __future__ import annotations

from typing import Any

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import Handle, RoomSettings
from tests.tui.conftest import ROOM, T0, said


class Room:
    """A room with three messages in it."""

    handle = Handle("sam")

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        entries = (said("a", 1, text="one"), said("b", 2, text="two"), said("c", 3, text="three"))
        return ev.Loaded(room, entries, (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def skills(self, room: Any) -> list:  # noqa: ANN401
        return []


def app() -> MyceliumApp:
    return MyceliumApp(Room(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]


def on(chat: MyceliumApp) -> str | None:
    """The message the chat's cursor is on."""
    timeline = chat.window.timeline
    if timeline.cursor is None:
        return None
    return str(timeline.views[timeline.cursor].row.id)


async def test_up_from_the_draft_goes_into_the_chat_and_down_comes_back() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        draft = tui.window.composer.draft
        assert draft.has_focus
        await pilot.press("up")
        assert tui.window.timeline.has_focus
        assert on(tui) == "c"
        await pilot.press("up", "up")
        assert on(tui) == "a"
        await pilot.press("up")
        assert on(tui) == "a"
        await pilot.press("down", "down", "down")
        assert draft.has_focus
        assert on(tui) is None


async def test_up_with_something_written_on_one_line_goes_up_too() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press(*"half a thought")
        await pilot.press("up")
        assert tui.window.timeline.has_focus
        await pilot.press("down")
        draft = tui.window.composer.draft
        assert draft.has_focus
        assert draft.text == "half a thought"


async def test_up_inside_a_draft_of_several_lines_moves_within_it() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        draft = tui.window.composer.draft
        await pilot.press(*"first", "ctrl+j", *"second")
        await pilot.press("up")
        assert draft.has_focus
        assert draft.cursor_location[0] == 0
        await pilot.press("up")
        assert tui.window.timeline.has_focus


async def test_up_inside_a_wrapped_line_moves_within_it() -> None:
    tui = app()
    async with tui.run_test(size=(60, 30)) as pilot:
        await pilot.pause()
        draft = tui.window.composer.draft
        draft.text = "a line long enough that it wraps onto a second line of the draft"
        draft.move_cursor(draft.document.end)
        await pilot.pause()
        await pilot.press("up")
        assert draft.has_focus
        await pilot.press("up")
        assert tui.window.timeline.has_focus


async def test_up_with_the_list_open_moves_in_the_list() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press("/")
        await pilot.pause()
        completions = tui.window.composer.completions
        assert completions.open
        await pilot.press("down", "up")
        assert tui.window.composer.draft.has_focus
