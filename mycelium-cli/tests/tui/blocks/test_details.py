# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A frozen block's Details: what isn't drawn on it, one to a row, leaving
out what wasn't recorded."""

from __future__ import annotations

from datetime import datetime

from mycelium.tui.data.blocks import frozen
from mycelium.tui.state.blocks.details import Detail, details
from mycelium.tui.state.blocks.model import Block, Facts
from tests.tui.blocks.helpers import FAILED, SHOW, facts


def _block(entry: dict) -> Block:
    (block,) = frozen.blocks({frozen.KEY: [entry]})
    return block


def test_a_runs_details_are_everything_its_block_leaves_off() -> None:
    entry = facts(FAILED, dirty=True)
    said = entry["facts"]
    ran = datetime.fromisoformat(said["at"]).astimezone()
    assert details(_block(entry)) == [
        Detail("Command", entry["command"]),
        Detail("Type", "test-run"),
        Detail("Commit", said["head"]),
        Detail("Branch", said["branch"]),
        Detail("Checkout", "uncommitted changes"),
        Detail("By", f"@{said['handle']}"),
        Detail("Ran", f"{ran:%Y-%m-%d %H:%M}"),
        Detail("Exit code", "1"),
    ]


def test_a_clean_checkout_is_said_and_an_unsaid_one_left_out() -> None:
    assert Detail("Checkout", "clean") in details(_block(facts(FAILED, dirty=False)))
    assert all(d.name != "Checkout" for d in details(_block(facts(FAILED, dirty=None))))


def test_an_excerpts_details_say_the_commit_and_lines_it_was_shown_at() -> None:
    said = {d.name: d.value for d in details(_block(SHOW))}
    assert said["Shown at"] == SHOW["data"]["at"]
    assert said["Lines"] == "lines 40–43 of 358"


def test_nothing_recorded_leaves_only_what_the_block_is() -> None:
    assert details(Block("x", "git-tree", "git diff a..b", Facts())) == [
        Detail("Command", "git diff a..b"),
        Detail("Type", "git-tree"),
    ]
