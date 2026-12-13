# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A frozen block drawn in place of its fence: its caption and byline, a
run in green or red, a type the TUI doesn't know as its text, a fence not
rendered yet as its source, and folding like code."""

from __future__ import annotations

import copy

from rich.console import Console

from mycelium.tui.data import pages
from mycelium.tui.data.blocks import frozen
from mycelium.tui.render import memory as memory_lines
from mycelium.tui.render.blocks import frame
from mycelium.tui.render.markdown import CODE_FOLD
from mycelium.tui.render.palette import DARK
from mycelium.tui.state.blocks.model import Block, Facts
from tests.tui.blocks.helpers import FAILED, NOW, RUN, TREE, color_of, facts, fence, plain, styled
from tests.tui.test_memory import memory


def test_a_passing_run_is_its_summary_in_green() -> None:
    drawing = styled(fence(RUN["source"]), [RUN])
    assert color_of(drawing, "526 passed") == DARK.green
    assert "exit 0" in drawing.plain


def test_a_failed_run_is_red_with_the_last_lines_it_printed() -> None:
    drawing = styled(fence(FAILED["source"]), [FAILED])
    assert color_of(drawing, "Tests  1 failed") == DARK.red
    assert "FAIL  src/lib/threads.test.ts > noticeLabel" in drawing.plain
    assert "exit 1" in drawing.plain


def test_a_dirty_checkout_is_said_in_the_byline() -> None:
    out = plain(fence(RUN["source"]), [facts(RUN, dirty=True)])
    assert "tui/notice-actions · uncommitted changes · @tui" in out


def test_a_type_it_doesnt_know_is_drawn_as_its_text() -> None:
    entry = {**RUN, "type": "git-blame", "text": "a1b2 first\nc3d4 second"}
    out = plain(fence(RUN["source"]), [entry])
    assert "a1b2 first" in out
    assert "c3d4 second" in out
    assert "git-blame" in out


def test_a_fence_not_rendered_yet_shows_its_source_and_a_note() -> None:
    out = plain(fence("type: git-tree\nbase: main"), [TREE])
    assert "base: main" in out
    assert "not rendered yet" in out
    assert "$ git diff" not in out


def test_a_block_matches_its_fence_wherever_it_moved() -> None:
    out = plain(fence(RUN["source"]) + "\nthen\n\n" + fence(TREE["source"]), [TREE, RUN])
    assert out.index("526 passed") < out.index("$ git diff")
    assert "not rendered yet" not in out


def test_a_closed_message_folds_a_long_block_like_code() -> None:
    entry = copy.deepcopy(FAILED)
    entry["data"]["tail"] = [f"line {i}" for i in range(10)]
    out = plain(fence(FAILED["source"]), [entry], open_=False)
    assert f"line {CODE_FOLD - 3}" in out
    assert f"line {CODE_FOLD - 2}" not in out
    # The summary and five tail lines are hidden behind one line saying so.
    assert f"{11 - CODE_FOLD + 1} more lines" in out
    assert "exit 1" in out


def test_the_memory_page_draws_its_blocks() -> None:
    page = pages.page(memory(fence(FAILED["source"]), meta={frozen.KEY: [FAILED]}), None)
    console = Console(width=90, color_system=None, record=True)
    for line in memory_lines.lines(page, DARK, NOW):
        console.print(line.drawn)
    out = console.export_text()
    assert "Tests  1 failed | 211 passed" in out
    assert "not rendered yet" not in out


def test_without_a_clock_the_byline_leaves_out_when() -> None:
    (block,) = frozen.blocks({frozen.KEY: [RUN]})
    assert frame.byline(block, None) == "as of a1bf016 · tui/notice-actions · @tui · exit 0"


def test_a_block_with_no_facts_still_says_it_was_frozen() -> None:
    assert frame.byline(Block("x", "git-tree", "", Facts()), NOW) == "frozen at save"


def test_a_narrow_byline_breaks_between_facts_never_inside_one() -> None:
    out = plain(fence(FAILED["source"]), [FAILED], width=44)
    byline = out.splitlines()[-3:]
    assert byline == [
        " as of a1bf016 · tui/notice-actions",
        " uncommitted changes · @design · 1h",
        " exit 1",
    ]
