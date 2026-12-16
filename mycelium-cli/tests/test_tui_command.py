# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A bare ``mycelium`` opens the TUI only for a person at a terminal, and the
TUI opens only once there's a hub, a sign-in it takes, and a room."""

from __future__ import annotations

import io
import sys

import pytest
import typer
from rich.text import Text

from mycelium import caller, cli, hub_check
from mycelium.commands import tui
from mycelium.config import MyceliumConfig
from mycelium.tui.data import ready
from mycelium.tui.first_room import FirstRoom
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import RoomListing, RoomName
from mycelium.tui.ui.screens.pick import PickScreen


class Terminal(io.StringIO):
    def __init__(self, *, tty: bool) -> None:
        super().__init__()
        self.tty = tty

    def isatty(self) -> bool:
        return self.tty


@pytest.mark.parametrize(
    ("stdin", "stdout", "pane", "opens"),
    [
        (True, True, None, True),
        (False, True, None, False),  # piped in
        (True, False, None, False),  # piped out
        (False, False, None, False),  # an agent's tool call, a script
        (True, True, "builder", False),  # an agent's pane has a terminal; still never
    ],
)
def test_a_bare_mycelium_opens_the_tui_only_for_a_person_at_a_terminal(  # noqa: PLR0913
    monkeypatch: pytest.MonkeyPatch, stdin: bool, stdout: bool, pane: str | None, opens: bool
) -> None:
    monkeypatch.setattr(sys, "stdin", Terminal(tty=stdin))
    monkeypatch.setattr(sys, "stdout", Terminal(tty=stdout))
    monkeypatch.setattr(caller, "in_agent_pane", lambda: pane)
    monkeypatch.delenv(caller.HANDLE_ENV, raising=False)
    assert tui.opens_bare() is opens


def test_a_bare_mycelium_never_opens_for_anything_acting_as_an_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A harness outside herdr: its shell has a terminal, and only the handle marks it.
    monkeypatch.setattr(sys, "stdin", Terminal(tty=True))
    monkeypatch.setattr(sys, "stdout", Terminal(tty=True))
    monkeypatch.setattr(caller, "in_agent_pane", lambda: None)
    monkeypatch.setenv(caller.HANDLE_ENV, "builder")
    assert not tui.opens_bare()
    monkeypatch.setenv(caller.HANDLE_ENV, "  ")
    assert tui.opens_bare()


def test_a_bare_mycelium_with_no_terminal_prints_the_help_as_before(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["mycelium"])
    monkeypatch.setattr(tui, "opens_bare", lambda: False)
    monkeypatch.setattr(tui, "open_bare", lambda: pytest.fail("opened the TUI"))
    with pytest.raises(SystemExit) as done:
        cli.run()
    assert done.value.code == 2  # noqa: PLR2004 - Click's code for help on no arguments
    # Plain, whether or not the help came out in color (CI forces it).
    assert "Usage: mycelium" in Text.from_ansi(capsys.readouterr().out).plain


def test_a_bare_mycelium_at_a_terminal_opens_the_tui(monkeypatch: pytest.MonkeyPatch) -> None:
    opened = []
    monkeypatch.setattr(sys, "argv", ["mycelium"])
    monkeypatch.setattr(tui, "opens_bare", lambda: True)
    monkeypatch.setattr(tui, "open_bare", lambda: opened.append(True))
    cli.run()
    assert opened == [True]


def test_a_command_never_opens_the_tui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["mycelium", "--version"])
    monkeypatch.setattr(tui, "opens_bare", lambda: True)
    monkeypatch.setattr(tui, "open_bare", lambda: pytest.fail("opened the TUI"))
    with pytest.raises(SystemExit) as done:
        cli.run()
    assert done.value.code == 0


# ── What to run first


def hub(monkeypatch: pytest.MonkeyPatch, *, answers: bool, signed_in: bool = True) -> None:
    status = 200 if answers else None
    monkeypatch.setattr(hub_check, "health", lambda url: hub_check.HubHealth(url, status))
    said = hub_check.CredentialCheck(
        source=None if not signed_in else "login",
        handle="sam" if signed_in else None,
        fix=None if signed_in else "Run `mycelium login` in a terminal here.",
    )
    monkeypatch.setattr(hub_check, "credential", lambda config: said)


def room(monkeypatch: pytest.MonkeyPatch, name: str | None) -> None:
    monkeypatch.setattr(caller, "room", lambda config, flag: caller.Answer(name, caller.DEFAULT))


def test_no_hub_says_how_to_get_one(monkeypatch: pytest.MonkeyPatch) -> None:
    hub(monkeypatch, answers=False)
    said = ready.check(MyceliumConfig())
    assert isinstance(said, ready.NotReady)
    assert "No hub answers at" in said.said
    assert "mycelium install" in said.said
    assert "mycelium up" in said.said


def test_a_hub_that_wants_a_sign_in_says_how(monkeypatch: pytest.MonkeyPatch) -> None:
    hub(monkeypatch, answers=True, signed_in=False)
    said = ready.check(MyceliumConfig())
    assert isinstance(said, ready.NotReady)
    assert "mycelium login" in said.said


def test_no_room_opens_on_the_room_switcher(monkeypatch: pytest.MonkeyPatch) -> None:
    hub(monkeypatch, answers=True)
    room(monkeypatch, None)
    assert ready.check(MyceliumConfig()) == ready.NoRoom()


class Listing:
    """A session whose room list is ``listed``."""

    def __init__(self, listed: object) -> None:
        self.listed = listed

    def rooms(self) -> object:
        return self.listed


@pytest.mark.parametrize(
    ("listed", "first"),
    [([], ""), (ev.Problem("Couldn't list the rooms: 503"), "Couldn't list the rooms: 503\n")],
)
def test_no_rooms_to_pick_says_how_to_get_one(
    listed: object, first: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(typer.Exit):
        tui._first_room(Listing(listed), light=False)  # ty: ignore[invalid-argument-type]  # noqa: SLF001
    said = capsys.readouterr().err
    assert said.startswith(first + "Pick a room to open first:")
    assert "mycelium room use <name>" in said


async def test_the_room_switcher_hands_back_the_room_picked_or_none() -> None:
    listed = [RoomListing(RoomName("dependencies"), False), RoomListing(RoomName("scratch"), True)]
    picker = FirstRoom(listed)
    async with picker.run_test() as pilot:
        await pilot.pause()
        assert isinstance(picker.screen, PickScreen)
        assert picker.screen.placeholder == "Pick a room to open"
        await pilot.press(*"scr", "enter")
    assert picker.return_value == RoomName("scratch")

    leaving = FirstRoom(listed)
    async with leaving.run_test() as pilot:
        await pilot.pause()
        await pilot.press("escape")
    assert leaving.return_value is None


def test_ready_with_the_terminals_room_or_the_one_given(monkeypatch: pytest.MonkeyPatch) -> None:
    hub(monkeypatch, answers=True)
    room(monkeypatch, "orchard")
    assert ready.check(MyceliumConfig()) == ready.Ready("orchard")
    assert ready.check(MyceliumConfig(), "dependencies") == ready.Ready("dependencies")
