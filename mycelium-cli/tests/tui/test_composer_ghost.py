# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""While the composer's list is open, the rest of its lit row shows faint
after the cursor: what of it is drawn, that it follows the lit row and the
typing, that it wraps as typed text would, and that it's never the draft's
text, so it can't be sent, put in by →, or left behind."""

from __future__ import annotations

import pytest
from rich.style import Style

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state.completion.ghost import rest
from mycelium.tui.state.completion.typing import Offer, typing_at
from tests.tui.conftest import ROOM, T0
from tests.tui.test_completion import Members


def _rest(text: str, insert: str, cursor: int | None = None) -> str:
    cursor = len(text) if cursor is None else cursor
    typing = typing_at(text, cursor)
    assert typing is not None
    return rest(text, cursor, typing, Offer("x", insert, insert, ""))


# ── What of the lit offer is drawn


@pytest.mark.parametrize(
    ("text", "insert", "ghost"),
    [
        # Julia's: an @ alone shows the whole handle of whoever's lit.
        ("@", "@lead", "lead"),
        ("thanks @bu", "@builder", "ilder"),
        # A silent or urgent mention keeps its mark: the rest is the handle's.
        ("@~bu", "@~builder", "ilder"),
        ("@!", "@!builder", "builder"),
        # Letter case aside, as the list matches.
        ("@BU", "@builder", "ilder"),
        # A memory's rest closes it.
        ("see [[dec", "[[decisions/strcase-pin-version]]", "isions/strcase-pin-version]]"),
        ("/en", "/engine", "gine"),
        # A handle or a key with capitals keeps them in its ghost.
        ("see [[rev", "[[Reviews/PR-1825]]", "iews/PR-1825]]"),
        # Typed in full: nothing left to show.
        ("@builder", "@builder", ""),
    ],
)
def test_the_ghost_is_the_rest_of_the_lit_offer(text: str, insert: str, ghost: str) -> None:
    assert _rest(text, insert) == ghost


def test_an_offer_that_doesnt_begin_with_whats_typed_shows_no_ghost() -> None:
    # A memory is offered for its key holding what's typed anywhere in it.
    assert _rest("see [[pin", "[[reviews/strcase-pin]]") == ""
    typing = typing_at("@bu", 3)
    assert typing is not None
    assert rest("@bu", 3, typing, None) == ""
    # A cursor that isn't in the word being typed has nothing of it to show.
    offer = Offer("builder", "@builder", "@builder", "")
    assert rest("@bu and", 6, typing, offer) == ""


def test_what_follows_the_cursor_in_the_word_counts() -> None:
    # Between what's typed and a closing ]] already there.
    assert _rest("see [[dec]]", "[[decisions/x]]", cursor=9) == "isions/x"
    # Back inside a handle: the part between.
    assert _rest("@buder", "@builder", cursor=3) == "il"
    # What's after it in the word doesn't end the offer: nothing fits between.
    assert _rest("@buxy", "@builder", cursor=3) == ""
    # A space ends the word, so what's past it doesn't count.
    assert _rest("@bu der", "@builder", cursor=3) == "ilder"


# ── In the composer


def _drawn(app: MyceliumApp, row: int = 0) -> str:
    strip = app.window.composer.draft.render_line(row)
    return "".join(seg.text for seg in strip).rstrip()


def _ghost_style(app: MyceliumApp, ghost: str) -> set[Style]:
    """The styles the ghost is drawn in, past its first letter (the cursor's)."""
    strip = app.window.composer.draft.render_line(0)
    drawn = [(ch, seg.style or Style()) for seg in strip for ch in seg.text]
    line = "".join(ch for ch, _ in drawn)
    at = line.index(ghost)
    return {drawn[i][1] for i in range(at + 1, at + len(ghost))}


async def test_the_ghost_follows_the_lit_row_and_the_typing() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        draft = composer.draft
        await pilot.press(*"hi @b")
        assert [o.id for o in composer.completions.found] == ["bolt", "builder"]
        assert draft.suggestion == "olt"
        assert _drawn(app) == "hi @bolt"
        assert draft.text == "hi @b"
        # Faint, in the palette's faint.
        faint = {
            s.color.triplet.hex for s in _ghost_style(app, "olt") if s.color and s.color.triplet
        }
        assert faint == {app.palette.faint}
        await pilot.press("down")
        assert draft.suggestion == "uilder"
        assert _drawn(app) == "hi @builder"
        await pilot.press("up")
        assert draft.suggestion == "olt"
        # A row lit another way (the mouse) is followed too.
        composer.completions.highlighted = 1
        await pilot.pause()
        assert draft.suggestion == "uilder"
        # Typing on narrows the list; the ghost is what's left of its lit row.
        await pilot.press("u", "i")
        assert draft.suggestion == "lder"
        assert _drawn(app) == "hi @builder"
        # Typing what matches nothing: no list, no ghost.
        await pilot.press("x")
        assert not composer.completions.open
        assert draft.suggestion == ""
        assert _drawn(app) == "hi @buix"


async def test_the_ghost_goes_when_the_list_closes_and_is_never_sent() -> None:
    session = Members()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        await pilot.press(*"hi @b")
        assert draft.suggestion == "olt"
        await pilot.press("escape")
        assert draft.suggestion == ""
        assert _drawn(app) == "hi @b"
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        assert session.sent == ["hi @b"]


async def test_tab_puts_the_offer_in_and_right_only_moves_the_cursor() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        await pilot.press(*"hi @b", "right")
        # At the draft's end with a ghost shown, → puts none of it in.
        assert draft.text == "hi @b"
        assert draft.suggestion == "olt"
        await pilot.press("left", "right")
        assert draft.text == "hi @b"
        assert draft.suggestion == "olt"
        await pilot.press("tab")
        assert draft.text == "hi @bolt "
        assert draft.suggestion == ""
        # Selecting text: no ghost while there's a selection.
        await pilot.press(*"@b", "shift+left")
        assert draft.suggestion == ""
        assert _drawn(app) == "hi @bolt @b"


async def test_a_memorys_ghost_closes_it() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        await pilot.press(*"see [[dec")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert draft.suggestion == "isions/strcase-pin-version]]"
        assert _drawn(app) == "see [[decisions/strcase-pin-version]]"
        assert draft.text == "see [[dec"


async def test_a_ghost_too_long_for_its_row_wraps_as_typing_would() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test(size=(60, 24)) as pilot:
        await pilot.pause()
        composer = app.window.composer
        draft = composer.draft
        width = draft.wrap_width
        # Typed, it fits the row to the last column; with its ghost it can't.
        typed = "a" * (width - 4) + " @b"
        assert len(typed) == width - 1
        await pilot.press(*typed)
        assert draft.suggestion == "olt"
        assert draft.wrapped_document.height == 2
        # The word moves down whole, as it would typed: "@b" and its ghost.
        assert _drawn(app, 0) == "a" * (width - 4)
        assert _drawn(app, 1) == "@bolt"
        assert draft.cursor_location == (0, len(typed))
        # Closed, the draft is one row again, its text as typed.
        await pilot.press("escape")
        assert draft.wrapped_document.height == 1
        assert _drawn(app, 0) == typed


async def test_an_edit_that_leaves_the_cursor_where_it_is_still_moves_the_ghost() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        await pilot.press(*"hi @bx", "left")
        # Back between the "b" and the "x": nothing offered ends in "x".
        assert draft.suggestion == ""
        await pilot.press("delete")
        assert draft.text == "hi @b"
        assert draft.suggestion == "olt"
        assert _drawn(app) == "hi @bolt"


async def test_leaving_the_draft_takes_the_ghost_with_the_list() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        await pilot.press(*"hi @b")
        assert draft.ghost is not None
        draft.blur()
        await pilot.pause()
        assert draft.ghost is None
        assert draft.suggestion == ""
