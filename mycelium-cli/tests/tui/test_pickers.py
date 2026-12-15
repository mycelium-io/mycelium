# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The palette, and the pickers behind it: what each lists, and what
choosing one does."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from mycelium.tui import choices, keymap
from mycelium.tui.app import MyceliumApp
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state.board import Board, Epic, Part, PartState
from mycelium.tui.state.memory import Upload
from mycelium.tui.state.model import (
    Episode,
    Handle,
    Member,
    MemberKind,
    MemoryKey,
    RoomSettings,
)
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.state.pick import Choice
from mycelium.tui.ui.screens.pick import PickScreen
from tests.tui.conftest import ROOM, T0

SAM, ADA = Handle("sam"), Handle("ada")


def task(key: str, minutes_ago: int | None, episode: str | None = "e") -> Part:
    return Part(
        key=MemoryKey(key),
        title=key.title(),
        state=PartState.WORKING,
        episode=Episode(f"{episode}-{key}") if episode else None,
        updated_at=None if minutes_ago is None else T0 - timedelta(minutes=minutes_ago),
    )


UPLOAD = Upload(MemoryKey("uploads/notes.md"), "notes.md", "text", 2048, ADA, T0)
MEMBERS = {
    SAM: Member(SAM, MemberKind.PERSON),
    Handle("zed"): Member(Handle("zed"), MemberKind.PERSON),
    ADA: Member(ADA, MemberKind.AGENT, owner=Handle("zed")),
    Handle("conductor"): Member(Handle("conductor"), MemberKind.ENGINE),
}


# ── What each lists


def test_the_palette_lists_every_named_command_with_its_key() -> None:
    listed = choices.commands()
    assert Choice("board", "Show the board", "ctrl+x b") in listed
    assert Choice("rooms", "Switch room", "ctrl+r") in listed
    named = {k.action for k in keymap.KEYS if k.named}
    assert {c.id for c in listed} == named
    # Not itself, nor a key that only means something in one part of the window.
    assert "palette" not in named
    assert "send" not in named


def test_every_command_the_palette_runs_is_the_apps() -> None:
    for command in choices.commands():
        assert hasattr(MyceliumApp, f"action_{command.id}"), command.id


def test_threads_are_every_task_with_one_newest_first() -> None:
    epic = Epic(task("launch", 30), 0, 2, path=(task("test", 5), task("ship", None)))
    board = Board(epics=(epic,), tasks=(task("alerts", 1), task("idea", 0, episode=None)))
    listed = choices.thread_choices(board)
    assert [c.label for c in listed] == ["Alerts", "Test", "Launch", "Ship"]
    assert listed[0] == Choice("e-alerts", "Alerts", "Working")


def test_files_say_what_they_are_and_who_put_them_there() -> None:
    assert choices.file_choices([UPLOAD]) == [
        Choice("uploads/notes.md", "notes.md", "text  2.0 KB  @ada")
    ]
    assert [choices.size(n) for n in (812, 4200, 1_300_000)] == ["812 B", "4.2 KB", "1.3 MB"]


def test_people_are_everyone_but_you_people_first() -> None:
    assert choices.people_choices(MEMBERS, SAM) == [
        Choice("zed", "@zed"),
        Choice("ada", "@ada", "agent · @zed's"),
        Choice("conductor", "@conductor", "engine"),
    ]


# ── What choosing does


class Answering:
    """A session with one of everything, that says what it was asked."""

    def __init__(self) -> None:
        self.handle = SAM
        self.asked: list[str] = []

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), tuple(MEMBERS.values()), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def board(self, room: Any) -> ev.BoardLoaded:  # noqa: ANN401
        self.asked.append("board")
        return ev.BoardLoaded(room, Board(tasks=(task("alerts", 1),)), ())

    def files(self, room: Any) -> list[Upload]:  # noqa: ANN401
        self.asked.append("files")
        return [UPLOAD]

    def thread(self, room: Any, episode: Any) -> ev.Problem:  # noqa: ANN401
        return ev.Problem("not here")


async def opened(app: MyceliumApp, pilot: Any, *keys: str) -> PickScreen:  # noqa: ANN401
    await pilot.press(*keys)
    await app.workers.wait_for_complete()
    await pilot.pause()
    assert isinstance(app.screen, PickScreen)
    return app.screen


async def test_the_palette_runs_what_is_chosen() -> None:
    session = Answering()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        picker = await opened(app, pilot, "ctrl+p")
        assert picker.placeholder == "Run a command"
        await pilot.press(*"file", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert session.asked == ["files"]
        assert isinstance(app.screen, PickScreen)
        assert app.screen.placeholder == "Link a file"


async def test_a_file_and_a_person_go_into_the_draft() -> None:
    app = MyceliumApp(Answering(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await opened(app, pilot, "ctrl+x", "f")
        await pilot.press("enter")
        await opened(app, pilot, "ctrl+x", "at")
        await pilot.press(*"ada", "enter")
        await pilot.pause()
        draft = app.window.composer.draft
        assert draft.text == "[[uploads/notes.md]] @ada "
        assert draft.has_focus


async def test_a_thread_chosen_is_opened() -> None:
    app = MyceliumApp(Answering(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await opened(app, pilot, "ctrl+x", "t")
        await pilot.press("enter")
        await pilot.pause()
        assert app.trail.here == ThreadRoute(ROOM, Episode("e-alerts"))
        # The read that listed them is the board's latest too.
        assert app.state.board is not None


async def test_nothing_to_pick_says_so_and_enter_picks_nothing() -> None:
    picker = PickScreen("Link a file", [], DARK)
    app = MyceliumApp(Answering(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    got: list[str | None] = []
    async with app.run_test() as pilot:
        await pilot.pause()
        app.push_screen(picker, got.append)
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        assert app.screen is picker
        await pilot.press("escape")
        await pilot.pause()
        assert got == [None]
