# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A ``/`` command sent from the composer, in the running TUI: its signature
over the draft, a missing argument said before anything runs, the question
before what spends turns or starts a program, and the draft cleared only
once the hub has done it."""

from __future__ import annotations

from typing import Any

import pytest
from textual.widgets import Static

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state import events as ev
from mycelium.tui.state.commands.machines import Program, Runner
from mycelium.tui.state.commands.plans import Ran, Runnable, Shown, WriteMemory
from mycelium.tui.state.memory import Listing
from mycelium.tui.state.model import Handle, Member, MemberKind, MemoryKey, RoomSettings
from mycelium.tui.ui.screens.confirm import ConfirmScreen
from tests.tui.conftest import ROOM, T0

SAM = Handle("sam")
SCOUT = Member(Handle("scout"), MemberKind.AGENT, owner=SAM)
LAPTOP = Runner(
    "r-laptop",
    "laptop",
    herdr=True,
    roots=("/home/sam/code",),
    programs=(Program("claude-code", "Claude Code", launchable=True),),
)


class Room:
    """A session in a room with @scout, that keeps what it sends."""

    def __init__(self) -> None:
        self.handle = SAM
        self.sent: list[str] = []

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), (SCOUT,), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def skills(self, room: Any) -> list:  # noqa: ANN401
        return []

    def send(self, room: Any, text: str, episode: Any) -> ev.Problem:  # noqa: ANN401
        self.sent.append(text)
        return ev.Problem("held for the test")


class Commands:
    """Where commands go, kept: what each would have done."""

    def __init__(
        self, result: Ran | ev.Problem | None = None, *, page: Shown | None = None
    ) -> None:
        self.ran: list[Runnable] = []
        self.result = result
        #: The page at every key, as the hub has it now; None for none there.
        self.page = page
        self.read: list[str] = []

    def machines(self) -> list[Runner]:
        return [LAPTOP]

    def shown(self, room: Any, key: str) -> Shown:  # noqa: ANN401
        self.read.append(key)
        return self.page or Shown("", 0)

    def version(self, room: Any, key: str) -> int | None:  # noqa: ANN401
        self.read.append(key)
        return self.page.version if self.page else None

    def run(self, room: Any, plan: Runnable) -> Ran | ev.Problem:  # noqa: ANN401
        self.ran.append(plan)
        return self.result or Ran("Done.")


def app_with(commands: Commands) -> tuple[MyceliumApp, Room]:
    session = Room()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    app.commands = commands  # ty: ignore[invalid-assignment]
    return app, session


def shown(app: MyceliumApp, line: str) -> str | None:
    found = app.screen.query_one(f"#{line}", Static)
    return str(found.render()) if found.display else None


async def test_a_command_shows_its_signature_with_the_argument_typed_lit() -> None:
    app, _ = app_with(Commands())
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        sign = composer.query_one("#signature", Static)
        assert not sign.display
        await pilot.press(*"/agent scout ")
        assert sign.display
        said = str(sign.render())
        assert said.startswith("/agent <handle> <harness> [folder] [machine]")
        assert "Which agent program to start" in said
        # Back to a message, it's gone.
        composer.clear()
        await pilot.press(*"hi")
        assert not sign.display


async def test_the_slash_list_puts_a_command_first_and_then_its_arguments_values() -> None:
    app, _ = app_with(Commands())
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press(*"/eng")
        picked = composer.completions.picked()
        assert picked is not None
        assert picked.insert == "/engine"
        await pilot.press("tab")
        assert composer.draft.text == "/engine "
        # The next argument's values are offered straight away.
        picked = composer.completions.picked()
        assert picked is not None
        assert picked.insert == "conductor"
        await pilot.press("enter")
        assert composer.draft.text == "/engine conductor "


async def test_a_missing_argument_is_said_and_the_draft_stays() -> None:
    commands = Commands()
    app, session = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press(*"/agent scout", "escape", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert shown(app, "problem") == (
            "Say the harness: /agent <handle> <harness> [folder] [machine]"
        )
        assert app.window.composer.draft.text == "/agent scout"
        assert commands.ran == []
        assert session.sent == []


async def test_a_command_that_runs_when_sent_clears_the_draft_once_done() -> None:
    commands = Commands(Ran("Added @conductor. Mention it to put it to work."))
    app, session = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/engine conductor"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert [type(p).__name__ for p in commands.ran] == ["AddEngine"]
        assert app.window.composer.draft.text == ""
        assert shown(app, "told") == "Added @conductor. Mention it to put it to work."
        assert session.sent == []


async def test_a_refusal_keeps_the_draft_to_try_again() -> None:
    commands = Commands(ev.Problem("Couldn't add @hello: @hello is in the room already"))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/engine hello"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.window.composer.draft.text == "/engine hello"
        assert shown(app, "problem") == "Couldn't add @hello: @hello is in the room already"
        assert shown(app, "told") is None


async def test_a_schedule_asks_first_and_nothing_is_saved_on_cancel() -> None:
    commands = Commands()
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/schedule @scout 1h check the board"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        assert app.screen.asked.title == "Wake @scout every 1h?"
        # Cancel has the focus: enter alone saves nothing.
        await pilot.press("enter")
        await pilot.pause()
        assert commands.ran == []
        assert app.window.composer.draft.text == "/schedule @scout 1h check the board"


async def test_an_agent_starts_without_asking_here() -> None:
    """The machine it starts on asks, so one yes there is enough."""
    commands = Commands(Ran("Asked laptop to start @scout with Claude Code."))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/agent scout claude-code"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert not isinstance(app.screen, ConfirmScreen)
        await app.workers.wait_for_complete()
        await pilot.pause()
        [plan] = commands.ran
        assert type(plan).__name__ == "StartAgent"
        assert app.window.composer.draft.text == ""
        assert shown(app, "told") == "Asked laptop to start @scout with Claude Code."


async def test_a_message_still_sends() -> None:
    commands = Commands()
    app, session = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "see /task in the docs"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        assert session.sent == ["see /task in the docs"]
        assert commands.ran == []


# ── /memory replaces only what was seen

PLAN = MemoryKey("context/plan")


async def test_memory_in_the_editor_opens_on_the_page_and_saves_over_that_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []

    def editor(app: Any, text: str) -> str:  # noqa: ANN401
        opened.append(text)
        return text + "\nShip on Friday."

    monkeypatch.setattr("mycelium.tui.ui.editing.edit", editor)
    commands = Commands(Ran("Updated context/plan."), page=Shown("# Plan", 4))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/memory context/plan"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert opened == ["# Plan"]
        assert commands.ran == [WriteMemory(PLAN, "# Plan\nShip on Friday.", 4)]
        assert app.window.composer.draft.text == ""


async def test_memory_left_as_it_was_isnt_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mycelium.tui.ui.editing.edit", lambda app, text: text)
    commands = Commands(page=Shown("# Plan", 4))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/memory context/plan"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert commands.ran == []
        assert shown(app, "told") == "Nothing changed, so context/plan wasn't saved."


async def test_memory_changed_meanwhile_is_refused_and_what_was_written_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("mycelium.tui.ui.editing.edit", lambda app, text: "Mine.")
    refused = ev.Problem("context/plan changed since you saw it, so this wasn't saved.")
    commands = Commands(refused, page=Shown("# Plan", 4))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.draft.text = "/memory context/plan"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.window.composer.draft.text == "/memory context/plan Mine."
        assert shown(app, "problem") == (
            "context/plan changed since you saw it, so this wasn't saved. "
            "What you wrote is in the draft."
        )


async def test_memory_written_inline_sends_the_version_the_list_showed() -> None:
    commands = Commands(page=Shown("# Plan", 9))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        app.window.composer.listed_memories(ROOM, [Listing(PLAN, "Plan", T0, version=4)])
        app.window.composer.draft.text = "/memory context/plan Ship."
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        # Not the 9 there now: a change since the list was shown is refused.
        assert commands.ran == [WriteMemory(PLAN, "Ship.", 4)]
        assert commands.read == []


async def test_memory_written_inline_before_the_list_is_read_sends_the_version_there() -> None:
    commands = Commands(page=Shown("# Plan", 9))
    app, _ = app_with(commands)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.window.composer.versions() is None
        app.window.composer.draft.text = "/memory context/plan Ship."
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert commands.ran == [WriteMemory(PLAN, "Ship.", 9)]
