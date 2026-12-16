# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Enter on a block of a memory's page, in the app: the block's menu, and
what choosing from it does."""

from __future__ import annotations

from typing import Any

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import pages
from mycelium.tui.state import events as ev
from mycelium.tui.state.blocks.interactive import FollowUp
from mycelium.tui.state.model import Handle, MemoryKey, RoomSettings
from mycelium.tui.ui.screens.pick import PickScreen
from tests.tui.blocks.helpers import CHECK, DIFF, FOLLOW_UP, fence
from tests.tui.conftest import ROOM, T0
from tests.tui.test_memory import memory

TEXT = fence(CHECK) + "\n" + fence(FOLLOW_UP) + "\n" + fence(DIFF["source"])


class Kept:
    """A session with one page holding a check, a follow-up and a diff."""

    handle = Handle("julia")

    def __init__(self) -> None:
        self.reads = 0

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def page(self, room: Any, key: Any) -> ev.PageLoaded:  # noqa: ANN401
        self.reads += 1
        read = memory(TEXT, meta={"mycelium-render": [DIFF]})
        return ev.PageLoaded(room, pages.page(read, None))


class Written:
    """Commands that record what they were asked to write."""

    def __init__(self) -> None:
        self.ticks: list[tuple[str, int, str, bool]] = []
        self.filed: list[tuple[str, int, str]] = []

    def tick(self, room: Any, key: str, *, read: int, source: str, ticked: bool) -> None:  # noqa: ANN401
        self.ticks.append((key, read, source, ticked))

    def file_follow_up(self, room: Any, key: str, *, read: int, follow_up: FollowUp) -> str:  # noqa: ANN401
        self.filed.append((key, read, follow_up.title))
        return "work/show-the-detour"


async def test_enter_on_a_check_ticks_it_at_the_version_shown_and_reads_the_page_again() -> None:
    session, written = Kept(), Written()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        app.commands = written  # ty: ignore[invalid-assignment]
        app.read_page("decisions/launch")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["tick"]
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert written.ticks == [("decisions/launch", 3, CHECK, True)]
        assert session.reads == 2


async def test_enter_on_a_follow_up_files_it() -> None:
    session, written = Kept(), Written()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        app.commands = written  # ty: ignore[invalid-assignment]
        app.read_page("decisions/launch")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("down", "enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["file"]
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert written.filed == [
            ("decisions/launch", 3, "Show the detour on the departures board")
        ]
        assert app.state.told == "Filed work/show-the-detour."


async def test_enter_on_a_diff_unfolds_it_and_again_folds_it() -> None:
    session = Kept()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        app.read_page("decisions/launch")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("down", "down", "enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["unfold", "copy-command", "details"]
        await pilot.press("enter")
        await pilot.pause()
        assert app.trail.unfolded == frozenset({DIFF["source"]})
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert app.trail.unfolded == frozenset()
        assert app.trail.page == MemoryKey("decisions/launch")


async def test_a_blocks_details_list_what_isnt_drawn_on_it_and_copy_one() -> None:
    session = Kept()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    copied: list[str] = []
    app.copy_to_clipboard = copied.append  # ty: ignore[invalid-assignment]
    async with app.run_test() as pilot:
        await pilot.pause()
        app.read_page("decisions/launch")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("down", "down", "enter")
        await pilot.pause()
        await pilot.press("down", "down", "enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert app.screen.placeholder == "Details of the git-diff"
        said = {c.id: c.detail for c in app.screen.choices}
        assert said["Command"] == DIFF["command"]
        assert said["Type"] == "git-diff"
        assert said["Commit"] == DIFF["facts"]["head"]
        assert said["Branch"] == DIFF["facts"]["branch"]
        assert said["By"] == f"@{DIFF['facts']['handle']}"
        await pilot.press(*"branch", "enter")
        await pilot.pause()
        assert copied == [DIFF["facts"]["branch"]]
        assert not isinstance(app.screen, PickScreen)
