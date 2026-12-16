# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Mentions marked in the draft as they're typed: which count (a member's or
a group's, never inside code, never a name that's no one here), where they
are in the text area's terms, and how they're drawn in each palette."""

from __future__ import annotations

from rich.color import Color
from rich.style import Style

from mycelium.tui.app import MyceliumApp
from mycelium.tui.render.palette import DARK, LIGHT
from mycelium.tui.state.mentioned import Mark, marks
from tests.tui.conftest import ROOM, T0
from tests.tui.test_completion import Members

PEOPLE = ("zed", "builder", "bolt")


def test_a_members_mention_is_marked_in_its_form() -> None:
    assert marks("hi @zed, @~builder and @!bolt", PEOPLE) == [
        Mark(0, 3, 7, "plain"),
        Mark(0, 9, 18, "silent"),
        Mark(0, 23, 29, "urgent"),
    ]


def test_a_name_thats_no_one_here_or_in_code_stays_plain() -> None:
    assert marks("@nobody and @zedd", PEOPLE) == []
    assert marks("run `@zed` here", PEOPLE) == []
    assert marks("```\n@zed\n```\nthen @bolt", PEOPLE) == [Mark(3, 5, 10, "plain")]
    # Not a mention where the hub wouldn't take one: inside a word.
    assert marks("mail zed@zed.dev", PEOPLE) == []


def test_groups_are_marked_and_rows_and_bytes_are_the_text_areas() -> None:
    assert marks("@here\ndétour (@all) @Zed", PEOPLE) == [
        Mark(0, 0, 5, "plain"),
        # "détour (" is nine bytes: the é is two.
        Mark(1, 9, 13, "plain"),
    ]


def _styles(app: MyceliumApp, row: int = 0) -> list[tuple[str, Style]]:
    """Each character on a line of the draft, as drawn, with its style."""
    strip = app.window.composer.draft.render_line(row)
    return [(ch, seg.style or Style()) for seg in strip for ch in seg.text]


def _style_of(drawn: list[tuple[str, Style]], word: str) -> Style:
    line = "".join(ch for ch, _ in drawn)
    at = line.index(word)
    styles = {drawn[i][1] for i in range(at, at + len(word))}
    assert len(styles) == 1, f"{word!r} is drawn in more than one style"
    return styles.pop()


async def test_the_draft_marks_mentions_as_typed_and_follows_the_palette() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        draft = app.window.composer.draft
        draft.text = "hi @builder `@zed` @nobody @~bolt"
        await pilot.pause()
        drawn = _styles(app)
        builder = _style_of(drawn, "@builder")
        assert builder.bold
        assert builder.color == Color.parse(DARK.accent)
        bolt = _style_of(drawn, "@~bolt")
        assert bolt.italic
        assert bolt.color == Color.parse(DARK.dim)
        for plain in ("@zed", "@nobody"):
            style = _style_of(drawn, plain)
            assert not style.bold
            assert style.color != Color.parse(DARK.accent)
        # Light: the same mention in the light palette's accent.
        app.action_toggle_theme()
        await pilot.pause()
        assert _style_of(_styles(app), "@builder").color == Color.parse(LIGHT.accent)


async def test_a_mention_is_marked_once_its_name_joins_the_room() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        composer.draft.text = "@newcomer hi"
        # The cursor off the mention, so it's drawn in its own style.
        composer.draft.move_cursor(composer.draft.document.end)
        await pilot.pause()
        assert not _style_of(_styles(app), "@newcomer").bold
        composer.know(ROOM, {**app.state.members, "newcomer": app.state.members["zed"]}, None, None)  # ty: ignore[invalid-argument-type]
        await pilot.pause()
        assert _style_of(_styles(app), "@newcomer").bold
