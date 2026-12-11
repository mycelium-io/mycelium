# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""How the chat's rows draw: a one-line row wraps under its own text, a day
line says the day, a key too long for its room loses its start, and the
editor ``ctrl+x e`` opens."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

from rich.console import Console, RenderableType
from rich.text import Text

from mycelium.tui.render import rows
from mycelium.tui.render.palette import DARK
from mycelium.tui.render.pieces import Labelled, from_the_left
from mycelium.tui.state import draft, timeline
from tests.tui.conftest import T0, notice

LOOK = rows.Look(DARK, now=T0)


def drawn(body: RenderableType, width: int) -> list[str]:
    console = Console(width=width, color_system=None, record=True)
    console.print(body)
    return [line.rstrip() for line in console.export_text().splitlines()]


def test_a_wrapped_notice_continues_under_its_text_not_its_time() -> None:
    long = replace(notice("n", 1, "filed"), title="a title long enough to need a second line")
    moved = timeline.NoticeRow(long)
    first, *rest = drawn(rows.row(moved, LOOK), 40)
    assert rest, "the notice should wrap at 40 columns"
    text_starts = rows.GUTTER
    assert first[:text_starts].strip()  # its time
    for line in rest:
        assert line[:text_starts].strip() == ""
        assert line[text_starts] != " "


def test_a_day_line_says_today_yesterday_or_the_date() -> None:
    def said(day: timedelta) -> str:
        row = timeline.DayRow(timeline.day_of(T0 - day))
        return drawn(rows.row(row, LOOK), 40)[0]

    assert said(timedelta(0)) == "Today"
    assert said(timedelta(days=1)) == "Yesterday"
    assert said(timedelta(days=3)).endswith(f" {(T0 - timedelta(days=3)).astimezone().day}")


def test_a_long_key_loses_its_start_whole_segments_first() -> None:
    key = "uploads/double-click-test-plan.markdown"
    assert from_the_left(key, 60) == key
    assert from_the_left("work/plans/double-click-test-plan", 26) == "…/double-click-test-plan"
    assert from_the_left(key, 12) == "…an.markdown"


def test_a_choice_keeps_its_title_and_cuts_its_key_from_the_left() -> None:
    line = Labelled(Text("Test Apple Pay on a real iPhone"), Text("failed/test-on-real-iphone"))
    assert drawn(line, 54) == ["Test Apple Pay on a real iPhone  …/test-on-real-iphone"]
    # Short of room, the key keeps its least and the title gives way.
    assert drawn(line, 40) == ["Test Apple Pay on a real …  …real-iphone"]


def test_ctrl_e_opens_visual_then_editor_then_nano_else_none() -> None:
    def chosen(env: dict[str, str], *, nano: bool) -> str | None:
        return draft.editor(env, lambda name: nano and name == "nano")

    assert chosen({"VISUAL": "code -w", "EDITOR": "vim"}, nano=True) == "code -w"
    assert chosen({"VISUAL": " ", "EDITOR": "vim"}, nano=True) == "vim"
    assert chosen({}, nano=True) == "nano"
    assert chosen({}, nano=False) is None
