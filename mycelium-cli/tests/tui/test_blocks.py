# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's frozen ``mycelium-render`` blocks, drawn in place of their
fences: read from its frontmatter, laid out, and drawn. Nothing runs."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console
from rich.style import Style
from rich.text import Text

from mycelium.tui.data import blocks as read
from mycelium.tui.data import clean, pages
from mycelium.tui.render import blocks as drawn
from mycelium.tui.render import memory as memory_lines
from mycelium.tui.render.markdown import CODE_FOLD, Context, render
from mycelium.tui.render.palette import DARK
from mycelium.tui.state.blocks import (
    FENCE,
    STATUS_WORDS,
    Block,
    Facts,
    FileStatus,
    RowKind,
    Run,
    Totals,
    Tree,
    TreeFile,
    source_key,
    tree_rows,
)
from tests.tui.test_memory import memory

CONTRACT: dict[str, Any] = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "render-blocks.json").read_text()
)
EXAMPLES: list[dict[str, Any]] = CONTRACT["examples"]
TREE = next(e for e in EXAMPLES if e["type"] == "git-tree")
RUN = next(e for e in EXAMPLES if e["type"] == "test-run" and e["facts"]["exit_code"] == 0)
FAILED = next(e for e in EXAMPLES if e["type"] == "test-run" and e["facts"]["exit_code"])
LIB = "mycelium-frontend/src/lib"

#: When these are drawn: two hours after the tree ran.
NOW = datetime(2026, 12, 12, 11, 30, tzinfo=UTC)


def facts(entry: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """``entry`` with its facts changed."""
    return {**entry, "facts": {**entry["facts"], **more}}


def fence(source: str) -> str:
    return f"```mycelium-render\n{source}\n```\n"


def plain(text: str, entries: list[dict[str, Any]], *, open_: bool = True, width: int = 90) -> str:
    frozen = {source_key(b.source): b for b in read.blocks({read.KEY: entries})}
    console = Console(width=width, color_system=None, record=True)
    console.print(render(text, Context(DARK, open=open_, blocks=frozen, now=NOW)))
    return "\n".join(line.rstrip() for line in console.export_text().splitlines())


def styled(text: str, entries: list[dict[str, Any]]) -> Text:
    """The drawing as one Text, styles kept, to find what a word is drawn in."""
    frozen = {source_key(b.source): b for b in read.blocks({read.KEY: entries})}
    console = Console(width=90, color_system="truecolor")
    lines = console.render_lines(render(text, Context(DARK, open=True, blocks=frozen, now=NOW)))
    out = Text()
    for line in lines:
        for seg in line:
            out.append(seg.text, seg.style or Style())
        out.append("\n")
    return out


def color_of(drawing: Text, word: str) -> str | None:
    at = drawing.plain.index(word)
    for span in drawing.spans:
        style = span.style if isinstance(span.style, Style) else Style.parse(span.style)
        if span.start <= at < span.end and style.color is not None:
            return style.color.triplet.hex if style.color.triplet else None
    return None


# ── Reading ─────────────────────────────────────────────────────────────────


def test_a_frozen_block_is_read_from_the_memorys_frontmatter() -> None:
    (tree, run) = read.blocks({read.KEY: [TREE, RUN]})
    assert tree.type == "git-tree"
    assert tree.source == TREE["source"]
    assert tree.facts.head == "d9bc9671e2b04c55a0f3c1f5e8a9b7d6c4e3f2a1"
    assert tree.facts.exit_code is None
    assert isinstance(tree.drawn, Tree)
    assert tree.drawn.files[2].path == f"{LIB}/view-page.test.ts"
    assert tree.drawn.files[2].test_of == f"{LIB}/view-page.ts"
    assert tree.drawn.folded[0].files == ("mycelium-frontend/package-lock.json",)
    assert tree.drawn.totals == Totals(5, 2395, 52)
    assert run.facts.exit_code == 0
    assert run.facts.at == datetime(2026, 12, 12, 9, 31, 12, tzinfo=UTC)


def test_the_tui_reads_the_contracts_key_and_fence() -> None:
    assert CONTRACT["key"] == read.KEY
    assert CONTRACT["fence"] == FENCE


@pytest.mark.parametrize("status", CONTRACT["statuses"])
def test_every_status_in_the_contract_has_a_word(status: str) -> None:
    assert STATUS_WORDS[FileStatus(status)]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["source"].split("\n")[-1])
def test_every_example_in_the_contract_is_read_and_drawn_in_place(example: dict) -> None:
    (block,) = read.blocks({read.KEY: [example]})
    assert block.type in CONTRACT["types"]
    assert block.drawn is not None
    assert set(example["facts"]) == set(CONTRACT["fact_fields"])
    out = plain(fence(example["source"]), [example])
    assert f"$ {example['command']}"[:40] in out
    assert "not rendered yet" not in out


def test_a_page_carries_its_frozen_blocks() -> None:
    got = pages.page(memory(fence(RUN["source"]), meta={read.KEY: [RUN]}), None)
    assert [b.type for b in got.blocks] == ["test-run"]


def test_a_page_without_any_has_none() -> None:
    assert pages.page(memory("x"), None).blocks == ()


@pytest.mark.parametrize(
    "kept",
    [
        "not a list",
        ["not a block"],
        [{"type": "git-tree"}],
        [{"source": "type: git-tree"}],
        [{"source": 3, "type": "git-tree"}],
    ],
)
def test_frontmatter_that_isnt_a_block_is_left_out(kept: object) -> None:
    assert read.blocks({read.KEY: kept}) == ()


def test_a_field_of_the_wrong_shape_reads_as_unsaid() -> None:
    entry = copy.deepcopy(RUN)
    entry["facts"] = {"exit_code": True, "dirty": "no", "at": "2026-12-12T09:30:00", "head": 7}
    entry["data"]["tail"] = ["kept", 3]
    (block,) = read.blocks({read.KEY: [entry]})
    # A bool isn't an exit code, a time without a zone doesn't say when.
    assert block.facts == Facts()
    assert isinstance(block.drawn, Run)
    assert block.drawn.tail == ("kept",)


def test_a_file_with_a_status_it_doesnt_know_is_left_out() -> None:
    entry = copy.deepcopy(TREE)
    entry["data"]["files"].append({"path": "x.py", "status": "unmerged", "added": 1})
    (block,) = read.blocks({read.KEY: [entry]})
    assert isinstance(block.drawn, Tree)
    assert "x.py" not in [f.path for f in block.drawn.files]


def test_a_type_it_doesnt_know_keeps_its_text() -> None:
    (block,) = read.blocks({read.KEY: [{**RUN, "type": "git-log", "text": "a1 first"}]})
    assert block.drawn is None
    assert block.text == "a1 first"


def test_escape_sequences_in_a_block_are_cleaned_like_any_room_text() -> None:
    entry = copy.deepcopy(FAILED)
    entry["data"]["tail"] = ["\x1b]52;c;aGk=\x07copied"]
    entry["command"] = "pytest \x1b[2J"
    page = clean.scrub(pages.page(memory("x", meta={read.KEY: [entry]}), None))
    (block,) = page.blocks
    assert "\x1b" not in block.command
    assert isinstance(block.drawn, Run)
    assert all("\x1b" not in line for line in block.drawn.tail)


# ── The tree ────────────────────────────────────────────────────────────────


def file(path: str, test_of: str | None = None) -> TreeFile:
    return TreeFile(path, FileStatus.ADDED, 1, 0, test_of)


def test_files_sit_under_their_folder_and_tests_under_their_source() -> None:
    rows = tree_rows(
        Tree(
            (
                file("src/b.py"),
                file("src/b_test.py", test_of="src/b.py"),
                file("tests/test_a.py", test_of="src/a.py"),
                file("src/a.py"),
                file("README.md"),
            )
        )
    )
    assert [(r.depth, r.name, r.kind) for r in rows] == [
        (0, "README.md", RowKind.FILE),
        (0, "src/", RowKind.FOLDER),
        (1, "a.py", RowKind.FILE),
        # A test in another folder says where it is.
        (2, "tests/test_a.py", RowKind.TEST),
        (1, "b.py", RowKind.FILE),
        (2, "b_test.py", RowKind.TEST),
    ]


def test_a_test_whose_source_didnt_change_is_a_file_of_its_folder() -> None:
    rows = tree_rows(Tree((file("tests/test_a.py", test_of="src/a.py"),)))
    assert [(r.name, r.kind) for r in rows] == [
        ("tests/", RowKind.FOLDER),
        ("test_a.py", RowKind.FILE),
    ]


def test_counts_say_what_kind_of_change() -> None:
    assert drawn.count(TreeFile("a", FileStatus.ADDED, 358, 0)) == "358"
    assert drawn.count(TreeFile("a", FileStatus.DELETED, 0, 40)) == "−40"
    assert drawn.count(TreeFile("a", FileStatus.MODIFIED, 5, 3)) == "+5 −3"
    assert drawn.count(TreeFile("a", FileStatus.RENAMED, 0, 0)) == ""
    assert drawn.count(TreeFile("a", FileStatus.ADDED, None, None)) == "binary"


def test_a_bar_is_sized_against_the_heaviest_file() -> None:
    assert drawn.bar(TreeFile("a", FileStatus.ADDED, 358, 0), 358) == drawn.BAR
    assert drawn.bar(TreeFile("a", FileStatus.ADDED, 179, 0), 358) == drawn.BAR // 2
    # Lines removed weigh as much as lines added.
    assert drawn.bar(TreeFile("a", FileStatus.DELETED, 0, 179), 358) == drawn.BAR // 2
    # Any change shows, however small.
    assert drawn.bar(TreeFile("a", FileStatus.MODIFIED, 1, 0), 358) == 1
    assert drawn.bar(TreeFile("a", FileStatus.RENAMED, 0, 0), 358) == 0
    assert drawn.bar(TreeFile("a", FileStatus.ADDED, None, None), 358) == 0


# ── Drawing ─────────────────────────────────────────────────────────────────


def test_a_git_tree_is_drawn_in_place_of_its_fence() -> None:
    out = plain("Review.\n\n" + fence(TREE["source"]), [TREE])
    assert "range: 904c6c1" not in out
    lines = out.splitlines()
    caption = next(line for line in lines if "$ git diff" in line)
    assert caption.endswith("git-tree")
    page = next(line for line in lines if "view-page.ts" in line)
    test = next(line for line in lines if "view-page.test.ts" in line)
    # The test is indented under its source, and the columns line up.
    assert test.index("view-page") > page.index("view-page")
    assert page.index("new") == test.index("new")
    assert page.rstrip().endswith("━" * drawn.BAR)
    assert "folded: lockfiles 1 file +1902 −47 · 5 files changed +2395 −52" in out
    assert "as of d9bc967 · pages/view · @builder · 2h" in out


def test_a_narrow_tree_drops_the_bar_and_cuts_folders_from_the_left() -> None:
    assert "━" not in plain(fence(TREE["source"]), [TREE], width=44)
    out = plain(fence(TREE["source"]), [TREE], width=24)
    assert "…/src/lib/" in out
    assert "mycelium-frontend/src/lib/" not in out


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
    entry = {**RUN, "type": "git-log", "text": "a1b2 first\nc3d4 second"}
    out = plain(fence(RUN["source"]), [entry])
    assert "a1b2 first" in out
    assert "c3d4 second" in out
    assert "git-log" in out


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
    page = pages.page(memory(fence(FAILED["source"]), meta={read.KEY: [FAILED]}), None)
    console = Console(width=90, color_system=None, record=True)
    for line in memory_lines.lines(page, DARK, NOW):
        console.print(line.drawn)
    out = console.export_text()
    assert "Tests  1 failed | 211 passed" in out
    assert "not rendered yet" not in out


def test_without_a_clock_the_byline_leaves_out_when() -> None:
    (block,) = read.blocks({read.KEY: [RUN]})
    assert drawn.byline(block, None) == "as of a1bf016 · tui/notice-actions · @tui · exit 0"


def test_a_block_with_no_facts_still_says_it_was_frozen() -> None:
    assert drawn.byline(Block("x", "git-tree", "", Facts()), NOW) == "frozen at save"


def test_a_narrow_byline_breaks_between_facts_never_inside_one() -> None:
    out = plain(fence(FAILED["source"]), [FAILED], width=44)
    byline = out.splitlines()[-3:]
    assert byline == [
        " as of a1bf016 · tui/notice-actions",
        " uncommitted changes · @design · 1h",
        " exit 1",
    ]


def test_the_bar_goes_before_any_name_is_cut() -> None:
    entry = copy.deepcopy(TREE)
    entry["data"]["files"][1]["path"] = f"{LIB}/a-name-long-enough-to-need-the-room.ts"
    out = plain(fence(TREE["source"]), [entry], width=64)
    assert "a-name-long-enough-to-need-the-room.ts" in out
    assert "━" not in out
    assert "━" in plain(fence(TREE["source"]), [TREE], width=64)
