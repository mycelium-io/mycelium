# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's frozen blocks, read from its frontmatter as the contract
freezes them, and read field by field since any agent can write them."""

from __future__ import annotations

import copy
from datetime import UTC, datetime

import pytest

from mycelium.tui.data import clean, pages
from mycelium.tui.data.blocks import frozen
from mycelium.tui.state.blocks.model import FENCE, Facts, Run
from mycelium.tui.state.blocks.tree import STATUS_WORDS, FileStatus, Totals, Tree
from tests.tui.blocks.helpers import CONTRACT, EXAMPLES, FAILED, LIB, RUN, TREE, fence, plain
from tests.tui.test_memory import memory


def test_a_frozen_block_is_read_from_the_memorys_frontmatter() -> None:
    (tree, run) = frozen.blocks({frozen.KEY: [TREE, RUN]})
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
    assert CONTRACT["key"] == frozen.KEY
    assert CONTRACT["fence"] == FENCE


@pytest.mark.parametrize("status", CONTRACT["statuses"])
def test_every_status_in_the_contract_has_a_word(status: str) -> None:
    assert STATUS_WORDS[FileStatus(status)]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e["source"].split("\n")[-1])
def test_every_example_in_the_contract_is_read_and_drawn_in_place(example: dict) -> None:
    (block,) = frozen.blocks({frozen.KEY: [example]})
    assert block.type in CONTRACT["types"]
    # One that couldn't run has no data, and is drawn as its text: the error.
    assert (block.drawn is None) == (example["data"] is None)
    assert set(example["facts"]) == set(CONTRACT["fact_fields"])
    out = plain(fence(example["source"]), [example])
    # Drawn in its fence's place: not the fence's text, and closed by its age.
    assert example["source"].splitlines()[0] not in out
    assert out.splitlines()[-1].rstrip().endswith("ago")
    assert "not rendered yet" not in out
    if example["data"] is None:
        assert example["text"].splitlines()[-1][:60] in out


def test_a_page_carries_its_frozen_blocks() -> None:
    got = pages.page(memory(fence(RUN["source"]), meta={frozen.KEY: [RUN]}), None)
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
    assert frozen.blocks({frozen.KEY: kept}) == ()


def test_a_field_of_the_wrong_shape_reads_as_unsaid() -> None:
    entry = copy.deepcopy(RUN)
    entry["facts"] = {"exit_code": True, "dirty": "no", "at": "2026-12-12T09:30:00", "head": 7}
    entry["data"]["tail"] = ["kept", 3]
    (block,) = frozen.blocks({frozen.KEY: [entry]})
    # A bool isn't an exit code, a time without a zone doesn't say when.
    assert block.facts == Facts()
    assert isinstance(block.drawn, Run)
    assert block.drawn.tail == ("kept",)


def test_a_file_with_a_status_it_doesnt_know_is_left_out() -> None:
    entry = copy.deepcopy(TREE)
    entry["data"]["files"].append({"path": "x.py", "status": "unmerged", "added": 1})
    (block,) = frozen.blocks({frozen.KEY: [entry]})
    assert isinstance(block.drawn, Tree)
    assert "x.py" not in [f.path for f in block.drawn.files]


def test_a_type_it_doesnt_know_keeps_its_text() -> None:
    (block,) = frozen.blocks({frozen.KEY: [{**RUN, "type": "git-blame", "text": "a1 first"}]})
    assert block.drawn is None
    assert block.text == "a1 first"


def test_escape_sequences_in_a_block_are_cleaned_like_any_room_text() -> None:
    entry = copy.deepcopy(FAILED)
    entry["data"]["tail"] = ["\x1b]52;c;aGk=\x07copied"]
    entry["command"] = "pytest \x1b[2J"
    page = clean.scrub(pages.page(memory("x", meta={frozen.KEY: [entry]}), None))
    (block,) = page.blocks
    assert "\x1b" not in block.command
    assert isinstance(block.drawn, Run)
    assert all("\x1b" not in line for line in block.drawn.tail)
