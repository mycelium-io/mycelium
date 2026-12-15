# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""→ goes from the chat into the panel beside it and ← comes back where it
left; ctrl+e is the end of the line, as in a shell, and the editor is
``ctrl+x e``; the completion list opens over the chat without moving it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests.tui.test_up_into_chat import app

if TYPE_CHECKING:
    import pytest


async def test_right_at_the_end_of_the_draft_goes_into_the_panel_and_left_comes_back() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+x", "s")
        await pilot.pause()
        draft, peek = tui.window.composer.draft, tui.window.peek
        await pilot.press("tab")
        assert draft.has_focus
        await pilot.press(*"hi", "left", "right")
        assert draft.has_focus
        assert draft.cursor_location == (0, 2)
        await pilot.press("right")
        assert peek.has_focus
        await pilot.press("left")
        assert draft.has_focus
        assert draft.text == "hi"


async def test_right_from_the_chats_messages_and_left_back_to_them() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+x", "s")
        await pilot.pause()
        await pilot.press("tab", "up")
        timeline = tui.window.timeline
        assert timeline.has_focus
        await pilot.press("right")
        assert tui.window.peek.has_focus
        await pilot.press("left")
        assert timeline.has_focus
        assert timeline.cursor is not None


async def test_right_with_no_panel_open_stays_put() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press(*"hi", "right")
        assert tui.window.composer.draft.has_focus
        await pilot.press("up", "right")
        assert tui.window.timeline.has_focus


async def test_right_with_the_list_open_stays_in_the_draft() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+x", "s")
        await pilot.pause()
        await pilot.press("tab", "/")
        await pilot.pause()
        assert tui.window.composer.completions.open
        await pilot.press("right")
        assert tui.window.composer.draft.has_focus


async def test_ctrl_e_goes_to_the_end_of_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr("mycelium.tui.ui.editing.edit", lambda _app, text: opened.append(text))
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press(*"hello", "home", "ctrl+e")
        assert tui.window.composer.draft.cursor_location == (0, 5)
        assert opened == []


async def test_ctrl_x_e_writes_the_draft_in_the_editor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mycelium.tui.ui.editing.edit", lambda _app, text: text + " and more")
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        await pilot.press(*"hello", "up", "ctrl+x", "e")
        await pilot.pause()
        draft = tui.window.composer.draft
        assert draft.has_focus
        assert draft.text == "hello and more"


async def test_the_list_opens_over_the_chat_without_moving_it() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        timeline = tui.window.timeline
        before = timeline.region
        await pilot.press("/")
        await pilot.pause()
        completions = tui.window.composer.completions
        assert completions.open
        assert timeline.region == before
        # Above the composer, on the chat's rows.
        assert completions.region.bottom <= tui.window.composer.region.y
        assert completions.region.y >= before.y
