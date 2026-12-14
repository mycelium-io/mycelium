# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""From the ``@`` list, the key that picks a member picks the mention's form:
enter or tab ``@name``, shift+enter ``@!name``, ctrl+enter (or cmd+enter)
``@~name``. Anywhere else those keys do what they did. The list names no keys;
the keys screen does, with what to type where a terminal sends them as enter."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mycelium.tui import keymap
from mycelium.tui.app import MyceliumApp
from mycelium.tui.state.completion.mentions import FORM_MARKS, in_form
from mycelium.tui.state.completion.typing import Offer
from tests.tui.conftest import ROOM, T0
from tests.tui.test_completion import Members

MENTIONS = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "mentions.json").read_text("utf-8")
)


def test_each_form_is_written_as_the_mentions_contract_writes_it() -> None:
    assert {form: f"@{mark}" for form, mark in FORM_MARKS.items()} == MENTIONS["sigils"]


#: How the TUI names the contract's ``mod``: a terminal seldom sees Cmd, so
#: Ctrl on every platform, and Cmd (super) where the terminal reports it.
MOD = ("ctrl", "super")


def _picks() -> dict[str, str]:
    """What each key the draft binds puts in from the @ list: ``typed`` for
    what was typed, else the form its action names."""
    picks: dict[str, str] = {}
    for key in keymap.KEYS:
        if key.where is not keymap.Where.DRAFT:
            continue
        for name in key.keys.split(","):
            if key.action in {"send", "complete"}:
                picks[name] = "typed"
            elif key.action.startswith("complete_as("):
                picks[name] = key.action.removeprefix("complete_as('").removesuffix("')")
    return picks


def test_the_keys_that_pick_a_form_are_the_contracts() -> None:
    wanted = {k: v for k, v in MENTIONS["pick_keys"].items() if not k.startswith("_")}
    picks = _picks()
    for key, form in wanted.items():
        names = [key.replace("mod+", f"{m}+") for m in MOD] if key.startswith("mod+") else [key]
        for name in names:
            assert picks.get(name) == form, name
        # A form is one the mentions contract writes, or what was typed.
        assert form == "typed" or form in MENTIONS["sigils"]
    # And the draft binds no other key to a form.
    named = {
        n
        for k in wanted
        for n in ([k.replace("mod+", f"{m}+") for m in MOD] if k.startswith("mod+") else [k])
    }
    assert set(picks) == named


def test_a_member_or_a_group_goes_in_as_the_form_picked() -> None:
    builder = Offer("builder", "@~builder", "@builder", "agent")
    assert in_form(builder, "interrupt").insert == "@!builder"
    assert in_form(builder, "mention").insert == "@builder"
    here = Offer("here", "@here", "@here", "group")
    assert in_form(here, "silent").insert == "@~here"
    # How the list says it doesn't change.
    assert in_form(builder, "interrupt").label == "@builder"


@pytest.mark.parametrize(
    ("typed", "key", "said"),
    [
        ("hi @b", "enter", "hi @bolt "),
        ("hi @b", "tab", "hi @bolt "),
        ("hi @b", "shift+enter", "hi @!bolt "),
        ("hi @b", "ctrl+enter", "hi @~bolt "),
        ("hi @b", "super+enter", "hi @~bolt "),
        # Shift or ctrl wins over what was typed after the @.
        ("hi @~bu", "shift+enter", "hi @!builder "),
        # Enter and tab keep it: the way to a form where the terminal sends
        # shift+enter and ctrl+enter as enter.
        ("hi @!bu", "enter", "hi @!builder "),
        ("hi @~bu", "tab", "hi @~builder "),
        # A group takes each form too.
        ("cc @he", "ctrl+enter", "cc @~here "),
        ("stop @al", "shift+enter", "stop @!all "),
    ],
)
async def test_the_key_that_picks_from_the_at_list_picks_the_form(
    typed: str, key: str, said: str
) -> None:
    session = Members()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press(*typed)
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert composer.completions.open
        await pilot.press(key)
        assert composer.draft.text == said
        assert not composer.completions.open
        assert session.sent == []


async def test_with_no_at_list_the_keys_do_what_they_did() -> None:
    session = Members()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        await pilot.press(*"hi", "shift+enter", *"there")
        assert draft.text == "hi\nthere"
        await pilot.press("ctrl+enter")
        assert draft.text == "hi\nthere"
        # Another list open: shift+enter is still a new line, picking nothing.
        await pilot.press(*" see [[thi")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.window.composer.completions.open
        await pilot.press("shift+enter")
        assert draft.text == "hi\nthere see [[thi\n"
        assert session.sent == []


async def test_the_at_list_names_no_keys() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        listed = app.window.composer.completions
        await pilot.press(*"hi @b")
        assert listed.open
        assert listed.option_count == len(listed.found)


def test_the_keys_screen_says_what_to_type_where_the_keys_arrive_as_enter() -> None:
    says = {k.shown: k.says for k in keymap.KEYS if k.action.startswith("complete_as(")}
    assert "type @!" in says["shift+enter"]
    assert "type @~" in says["ctrl+enter"]
