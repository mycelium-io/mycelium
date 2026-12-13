# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A frozen block drawn in place of its fence: its content and how long ago
it ran, nothing else about the run, "exit 1" in red only when it failed, a
run in green or red, a type the TUI doesn't know as its text, a fence not
rendered yet as its source, and folding like code."""

from __future__ import annotations

import copy
from datetime import timedelta

from rich.console import Console

from mycelium.tui.data import pages
from mycelium.tui.data.blocks import frozen
from mycelium.tui.render import memory as memory_lines
from mycelium.tui.render.blocks import frame
from mycelium.tui.render.markdown import CODE_FOLD
from mycelium.tui.render.palette import DARK
from tests.tui.blocks.helpers import (
    DIFF,
    FAILED,
    LOG,
    NOW,
    RUN,
    SHOW,
    TREE,
    color_of,
    facts,
    fence,
    plain,
    styled,
)
from tests.tui.test_memory import memory


def test_a_passing_run_is_its_summary_in_green() -> None:
    drawing = styled(fence(RUN["source"]), [RUN])
    assert color_of(drawing, "526 passed") == DARK.green
    # A run that passed says so in its summary; its exit code isn't drawn.
    assert "exit 0" not in drawing.plain
    assert color_of(drawing, "1h ago") == DARK.faint


def test_a_failed_run_is_red_with_the_last_lines_it_printed() -> None:
    drawing = styled(fence(FAILED["source"]), [FAILED])
    assert color_of(drawing, "Tests  1 failed") == DARK.red
    assert "FAIL  src/lib/threads.test.ts > noticeLabel" in drawing.plain
    assert color_of(drawing, "exit 1") == DARK.red


def test_nothing_about_the_run_but_its_age_is_drawn_on_the_block() -> None:
    for entry in (RUN, FAILED, TREE, DIFF, SHOW, LOG):
        out = plain(fence(entry["source"]), [facts(entry, dirty=True)], width=200)
        said = entry["facts"]
        assert entry["command"] not in out, entry["type"]
        assert f"$ {entry['command'][:12]}" not in out, entry["type"]
        assert entry["type"] not in out, entry["type"]
        if entry is not LOG:  # a log's range and rows are commits
            assert said["head"][:7] not in out, entry["type"]
        assert said["branch"] not in out, entry["type"]
        assert f"@{said['handle']} ·" not in out.splitlines()[-1], entry["type"]
        assert "uncommitted changes" not in out, entry["type"]
        assert out.splitlines()[-1].rstrip().endswith(" ago"), entry["type"]


def test_a_type_it_doesnt_know_is_drawn_as_its_text() -> None:
    entry = {**RUN, "type": "git-blame", "text": "a1b2 first\nc3d4 second"}
    out = plain(fence(RUN["source"]), [entry])
    assert "a1b2 first" in out
    assert "c3d4 second" in out


def test_a_fence_not_rendered_yet_shows_its_source_and_a_note() -> None:
    out = plain(fence("type: git-tree\nbase: main"), [TREE])
    assert "base: main" in out
    assert "not rendered yet" in out
    assert "files changed" not in out
    # Its fence's language isn't labeled over it either.
    assert "mycelium-render" not in out


def test_a_block_matches_its_fence_wherever_it_moved() -> None:
    out = plain(fence(RUN["source"]) + "\nthen\n\n" + fence(TREE["source"]), [TREE, RUN])
    assert out.index("526 passed") < out.index("5 files changed")
    assert "not rendered yet" not in out


def test_a_closed_message_folds_a_long_block_like_code() -> None:
    entry = copy.deepcopy(FAILED)
    entry["data"]["tail"] = [f"line {i}" for i in range(10)]
    out = plain(fence(FAILED["source"]), [entry], open_=False)
    assert f"line {CODE_FOLD - 3}" in out
    assert f"line {CODE_FOLD - 2}" not in out
    # The summary and five tail lines are hidden behind one line saying so.
    assert f"{11 - CODE_FOLD + 1} more lines" in out
    # The fold never hides that the run failed.
    assert "exit 1" in out.splitlines()[-1]


def test_the_memory_page_draws_its_blocks() -> None:
    page = pages.page(memory(fence(FAILED["source"]), meta={frozen.KEY: [FAILED]}), None)
    console = Console(width=90, color_system=None, record=True)
    for line in memory_lines.lines(page, DARK, NOW):
        console.print(line.drawn)
    out = console.export_text()
    assert "Tests  1 failed | 211 passed" in out
    assert "not rendered yet" not in out


def test_without_a_clock_a_run_that_passed_ends_on_its_last_line() -> None:
    (block,) = frozen.blocks({frozen.KEY: [RUN]})
    assert frame.since(block.facts.at, None) == ""
    out = plain(fence(RUN["source"]), [RUN], now=None)
    assert out.split("\n")[-1].strip() == "526 passed in 41.2s"


def test_a_block_with_no_facts_has_nothing_under_it() -> None:
    out = plain(fence(RUN["source"]), [{**RUN, "facts": {}}])
    # split, not splitlines, so an empty row at the end would show.
    assert out.split("\n")[-1].strip() == "526 passed in 41.2s"
    assert "frozen at save" not in out


def test_how_long_ago_is_said_in_words() -> None:
    assert frame.since(NOW, NOW) == "just now"
    assert frame.since(NOW - timedelta(minutes=5), NOW) == "5m ago"
    assert frame.since(None, NOW) == ""


def test_a_narrow_block_keeps_exit_1_and_its_age_on_one_row() -> None:
    out = plain(fence(FAILED["source"]), [FAILED], width=24)
    last = out.splitlines()[-1].strip()
    assert last.startswith("exit 1")
    assert last.endswith("1h ago")
