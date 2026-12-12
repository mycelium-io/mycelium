# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A check and a follow-up: read from their fence, drawn with what readers
did, and the menu enter offers for them."""

from __future__ import annotations

from typing import Any

import pytest

from mycelium.tui.data import pages
from mycelium.tui.data.blocks import interactive as kept
from mycelium.tui.render import memory as memory_lines
from mycelium.tui.render.palette import DARK
from mycelium.tui.state.blocks.acts import BlockAct, find, offers
from mycelium.tui.state.blocks.interactive import (
    FENCES,
    Acted,
    Check,
    Filed,
    FollowUp,
    Ticked,
    fields,
    interactive,
)
from mycelium.tui.state.blocks.model import BlockRef
from mycelium.tui.state.memory import Page
from tests.tui.blocks.helpers import (
    ACTIONS,
    CHECK,
    DIFF,
    FILED,
    FOLLOW_UP,
    NOW,
    TICKED,
    TREE,
    check,
    fence,
    follow_up,
    plain,
)
from tests.tui.test_memory import memory

CHECKED = BlockRef("mycelium-check", CHECK)
TO_FILE = BlockRef("mycelium-follow-up", FOLLOW_UP)
RECEIPT = "The receipt email reads right on an iPhone."
REFUND = "Draw the refund state in the checkout"


def test_the_fences_and_the_key_are_the_contracts() -> None:
    assert ACTIONS["fences"] == FENCES
    assert ACTIONS["key"] == kept.KEY


def test_a_fence_says_its_fields_one_to_a_line_then_its_text() -> None:
    assert fields("for: @julia\nfor: ana\ntitle: a: b\nThe rest", frozenset({"for", "title"})) == (
        # Only the first colon splits, and a name said twice keeps the first.
        {"for": "@julia", "title": "a: b"},
        "The rest",
    )
    # A line that isn't a field ends them, though a field follows.
    assert fields("Look: here\nfor: julia", frozenset({"for"})) == ({}, "Look: here\nfor: julia")


def test_a_check_and_a_follow_up_are_read_from_their_fence() -> None:
    assert interactive("mycelium-check", CHECK) == Check(CHECK, RECEIPT, "julia")
    assert interactive("mycelium-follow-up", FOLLOW_UP) == FollowUp(
        FOLLOW_UP, REFUND, "design", "The sheet has no state for a refund in progress."
    )


@pytest.mark.parametrize(
    ("language", "source"),
    [
        ("mycelium-check", "for: julia"),
        ("mycelium-follow-up", "for: design\nNo title."),
        ("mycelium-follow-up", CHECK),
        ("mycelium-render", CHECK),
    ],
)
def test_a_fence_missing_what_it_needs_is_no_interactive_block(language: str, source: str) -> None:
    assert interactive(language, source) is None


def test_what_readers_did_is_read_from_the_frontmatter() -> None:
    unfiled = {**FILED, "task": None}
    stranger = {**TICKED, "kind": "ask"}
    acted = kept.acted({kept.KEY: [TICKED, FILED, unfiled, stranger, {"source": 3}, "x"]})
    assert acted[CHECKED].ticked == Ticked("julia", NOW.replace(hour=10, minute=5))
    assert acted[TO_FILE].filed == Filed(
        "work/draw-the-refund-state-in-the-checkout", "julia", NOW.replace(hour=10, minute=6)
    )
    assert len(acted) == 2


def test_a_check_is_a_box_with_who_its_for() -> None:
    out = plain(check(), [])
    assert f"☐ {RECEIPT}" in out
    assert out.rstrip().endswith("for @julia")
    assert "not rendered yet" not in out


def test_a_ticked_check_says_who_ticked_it_and_when() -> None:
    acted = {CHECKED: Acted(ticked=Ticked("julia", NOW.replace(hour=10)))}
    out = plain(check(), [], acted=acted)
    assert f"☑ {RECEIPT}" in out
    assert "ticked by @julia · 1h" in out


def test_a_tick_on_the_same_text_in_another_fence_is_not_this_ones() -> None:
    acted = {BlockRef("mycelium-follow-up", CHECK): Acted(ticked=Ticked("julia"))}
    assert f"☐ {RECEIPT}" in plain(check(), [], acted=acted)


def test_a_follow_up_is_its_title_and_who_its_for_and_once_filed_its_task() -> None:
    fresh = plain(follow_up(), []).splitlines()
    assert f"→ {REFUND}" in fresh[0]
    assert fresh[0].rstrip().endswith("for @design")
    assert fresh[1].strip() == "The sheet has no state for a refund in progress."
    acted = {TO_FILE: Acted(filed=Filed("work/draw-the-refund-state", "julia"))}
    out = plain(follow_up(), [], acted=acted)
    assert f"✓ {REFUND}" in out
    assert "filed as work/draw-the-refund-state · by @julia" in out


def page_of(text: str, meta: dict[str, Any] | None = None) -> Page:
    return pages.page(memory(text, meta=meta), None)


def test_each_block_on_a_page_is_a_row_enter_stops_on() -> None:
    text = "Before.\n\n" + check() + "\nBetween.\n\n" + follow_up() + "\nAfter."
    lines = memory_lines.lines(page_of(text), DARK, NOW)
    stops = [line.block for line in lines if line.selectable]
    assert stops == [CHECKED, TO_FILE]


def offered(
    text: str,
    block: BlockRef,
    meta: dict[str, Any] | None = None,
    *,
    unfolded: bool = False,
    can_write: bool = True,
) -> list[BlockAct]:
    found = find(page_of(text, meta), block)
    return [o.act for o in offers(found, unfolded=unfolded, can_write=can_write)]


def test_a_check_offers_a_tick_and_once_ticked_an_untick() -> None:
    assert offered(check(), CHECKED) == [BlockAct.TICK]
    assert offered(check(), CHECKED, {kept.KEY: [TICKED]}) == [BlockAct.UNTICK]


def test_a_follow_up_offers_filing_and_once_filed_opening_its_task() -> None:
    assert offered(follow_up(), TO_FILE) == [BlockAct.FILE]
    assert offered(follow_up(), TO_FILE, {kept.KEY: [FILED]}) == [BlockAct.OPEN_TASK]


def test_a_reader_with_no_handle_is_offered_no_write() -> None:
    assert offered(check(), CHECKED, can_write=False) == []
    assert offered(follow_up(), TO_FILE, can_write=False) == []
    # Opening a filed task writes nothing.
    filed = offered(follow_up(), TO_FILE, {kept.KEY: [FILED]}, can_write=False)
    assert filed == [BlockAct.OPEN_TASK]


def test_a_diff_offers_to_unfold_and_unfolded_to_fold() -> None:
    meta = {"mycelium-render": [DIFF]}
    ref = BlockRef("mycelium-render", DIFF["source"])
    assert offered(fence(DIFF["source"]), ref, meta) == [BlockAct.UNFOLD, BlockAct.COPY_COMMAND]
    assert offered(fence(DIFF["source"]), ref, meta, unfolded=True)[0] is BlockAct.FOLD


def test_a_frozen_block_offers_its_command_and_one_not_rendered_its_text() -> None:
    meta = {"mycelium-render": [TREE]}
    ref = BlockRef("mycelium-render", TREE["source"])
    assert offered(fence(TREE["source"]), ref, meta) == [BlockAct.COPY_COMMAND]
    later = "type: git-tree\nrange: main..HEAD"
    assert offered(fence(later), BlockRef("mycelium-render", later)) == [BlockAct.COPY_SOURCE]


def test_a_frozen_entry_with_the_same_text_is_not_drawn_in_a_checks_place() -> None:
    lookalike = {**TREE, "source": CHECK}
    out = plain(check(), [lookalike])
    assert f"☐ {RECEIPT}" in out
    assert "git-tree" not in out
