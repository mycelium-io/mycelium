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
    CHECK as CHECK_TYPE,
)
from mycelium.tui.state.blocks.interactive import (
    FOLLOW_UP as FOLLOW_UP_TYPE,
)
from mycelium.tui.state.blocks.interactive import (
    Acted,
    Check,
    Filed,
    FollowUp,
    Ticked,
    fields,
    interactive,
)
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
    fence,
    plain,
)
from tests.tui.test_memory import memory

RECEIPT = "The receipt email reads right on an iPhone."
REFUND = "Draw the refund state in the checkout"


def test_the_types_the_key_and_the_fields_are_the_contracts() -> None:
    assert ACTIONS["types"] == [CHECK_TYPE, FOLLOW_UP_TYPE]
    assert ACTIONS["key"] == kept.KEY
    state = {name: sorted(said) for name, said in ACTIONS["state_fields"].items()}
    assert sorted(TICKED["checked"]) == state["checked"]
    assert sorted(FILED["filed"]) == state["filed"]


def test_a_fence_says_its_fields_one_to_a_line_then_its_text() -> None:
    assert fields("type: check\nfor: @julia\nfor: ana\ntext: a: b\nThe rest") == (
        # Only the first colon splits, and a name said twice keeps the first.
        {"type": "check", "for": "@julia", "text": "a: b"},
        "The rest",
    )
    # A line that isn't a field ends them, though a field follows.
    assert fields("type: check\nLook: here\nfor: julia") == (
        {"type": "check"},
        "Look: here\nfor: julia",
    )


def test_a_check_and_a_follow_up_are_read_from_their_fence() -> None:
    assert interactive(CHECK) == Check(CHECK, RECEIPT, "julia")
    assert interactive(FOLLOW_UP) == FollowUp(
        FOLLOW_UP, REFUND, "design", "The sheet has no state for a refund in progress."
    )


def test_a_checks_text_can_be_the_lines_after_its_fields() -> None:
    source = "type: check\nfor: julia\nThe receipt reads right."
    assert interactive(source) == Check(source, "The receipt reads right.", "julia")


@pytest.mark.parametrize(
    "source",
    ["type: check\nfor: julia", "type: follow-up\nfor: design\nNo title.", TREE["source"]],
)
def test_a_fence_missing_what_it_needs_is_no_interactive_block(source: str) -> None:
    assert interactive(source) is None


def test_what_readers_did_is_read_from_the_frontmatter() -> None:
    acted = kept.acted({kept.KEY: [TICKED, FILED, {"source": 3}, "x"]})
    assert acted[CHECK].ticked == Ticked("julia", NOW.replace(hour=10, minute=5), 7)
    assert acted[FOLLOW_UP].filed == Filed(
        "work/draw-the-refund-state-in-the-checkout", "julia", NOW.replace(hour=10, minute=6)
    )
    assert len(acted) == 2


def test_a_check_is_a_box_with_who_its_for() -> None:
    out = plain(fence(CHECK), [])
    assert f"☐ {RECEIPT}" in out
    assert out.rstrip().endswith("for @julia")
    assert "not rendered yet" not in out


def test_a_ticked_check_says_who_ticked_it_and_when() -> None:
    acted = {CHECK: Acted(ticked=Ticked("julia", NOW.replace(hour=10), 7))}
    out = plain(fence(CHECK), [], acted=acted)
    assert f"☑ {RECEIPT}" in out
    assert "ticked by @julia · 1h" in out


def test_a_follow_up_is_its_title_and_who_its_for_and_once_filed_its_task() -> None:
    fresh = plain(fence(FOLLOW_UP), []).splitlines()
    assert f"→ {REFUND}" in fresh[0]
    assert fresh[0].rstrip().endswith("for @design")
    assert fresh[1].strip() == "The sheet has no state for a refund in progress."
    acted = {FOLLOW_UP: Acted(filed=Filed("work/draw-the-refund-state", "julia"))}
    out = plain(fence(FOLLOW_UP), [], acted=acted)
    assert f"✓ {REFUND}" in out
    assert "filed as work/draw-the-refund-state · by @julia" in out


def test_a_frozen_entry_for_a_check_is_drawn_as_frozen() -> None:
    # A check never has one; one there was written by something else, and
    # is drawn as what it says it is rather than as a box to tick.
    lookalike = {**TREE, "source": CHECK}
    out = plain(fence(CHECK), [lookalike])
    assert "5 files changed" in out
    assert "receipt email" not in out


def page_of(text: str, meta: dict[str, Any] | None = None) -> Page:
    return pages.page(memory(text, meta=meta), None)


def test_each_block_on_a_page_is_a_row_enter_stops_on() -> None:
    text = "Before.\n\n" + fence(CHECK) + "\nBetween.\n\n" + fence(FOLLOW_UP) + "\nAfter."
    lines = memory_lines.lines(page_of(text), DARK, NOW)
    stops = [line.block for line in lines if line.selectable]
    assert stops == [CHECK, FOLLOW_UP]


def offered(
    text: str,
    block: str,
    meta: dict[str, Any] | None = None,
    *,
    unfolded: bool = False,
    can_write: bool = True,
) -> list[BlockAct]:
    found = find(page_of(text, meta), block)
    return [o.act for o in offers(found, unfolded=unfolded, can_write=can_write)]


def test_a_check_offers_a_tick_and_once_ticked_an_untick() -> None:
    assert offered(fence(CHECK), CHECK) == [BlockAct.TICK]
    assert offered(fence(CHECK), CHECK, {kept.KEY: [TICKED]}) == [BlockAct.UNTICK]


def test_a_follow_up_offers_filing_and_once_filed_opening_its_task() -> None:
    assert offered(fence(FOLLOW_UP), FOLLOW_UP) == [BlockAct.FILE]
    assert offered(fence(FOLLOW_UP), FOLLOW_UP, {kept.KEY: [FILED]}) == [BlockAct.OPEN_TASK]


def test_a_reader_with_no_handle_is_offered_no_write() -> None:
    assert offered(fence(CHECK), CHECK, can_write=False) == []
    assert offered(fence(FOLLOW_UP), FOLLOW_UP, can_write=False) == []
    # Opening a filed task writes nothing.
    filed = offered(fence(FOLLOW_UP), FOLLOW_UP, {kept.KEY: [FILED]}, can_write=False)
    assert filed == [BlockAct.OPEN_TASK]


def test_a_diff_offers_to_unfold_and_unfolded_to_fold() -> None:
    meta = {"mycelium-render": [DIFF]}
    ref = DIFF["source"]
    assert offered(fence(DIFF["source"]), ref, meta) == [
        BlockAct.UNFOLD,
        BlockAct.COPY_COMMAND,
        BlockAct.DETAILS,
    ]
    assert offered(fence(DIFF["source"]), ref, meta, unfolded=True)[0] is BlockAct.FOLD


def test_a_frozen_block_offers_its_command_and_details_and_one_not_rendered_its_text() -> None:
    meta = {"mycelium-render": [TREE]}
    ref = TREE["source"]
    assert offered(fence(TREE["source"]), ref, meta) == [BlockAct.COPY_COMMAND, BlockAct.DETAILS]
    later = "type: git-tree\nrange: main..HEAD"
    assert offered(fence(later), later) == [BlockAct.COPY_SOURCE]


def test_a_tick_with_no_one_who_ticked_and_a_filing_with_no_task_are_not_kept() -> None:
    nobody = {"source": CHECK, "checked": {"at": TICKED["checked"]["at"]}}
    no_task = {"source": FOLLOW_UP, "filed": {"by": "julia", "key": ""}}
    acted = kept.acted({kept.KEY: [nobody, no_task]})
    assert acted[CHECK].ticked is None
    assert acted[FOLLOW_UP].filed is None
    assert offered(fence(CHECK), CHECK, {kept.KEY: [nobody]}) == [BlockAct.TICK]
    assert offered(fence(FOLLOW_UP), FOLLOW_UP, {kept.KEY: [no_task]}) == [BlockAct.FILE]


def test_who_its_for_is_a_handle_with_or_without_its_at() -> None:
    found = interactive("type: check\nfor: @julia\ntext: Look.")
    assert isinstance(found, Check)
    assert found.reader == "julia"
