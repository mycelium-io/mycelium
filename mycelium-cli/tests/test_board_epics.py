# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Epics in the terminal: drawn as the hub works them out, never re-derived."""

import json
from pathlib import Path

from mycelium.board import epics
from mycelium.terminal import Console
from mycelium_backend_client.models import WaitingItem

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "board-vocabulary.json").read_text()
)["epic"]


def part(key: str, title: str, state: str, **more) -> dict:
    return {"key": key, "title": title, "state": state, "waiting_on": [], **more}


EPIC = {
    **part("work/advisory", "Respond to SC-2026-0419", "working", holder="builder"),
    "lead": "builder",
    "done": 1,
    "total": 4,
    "steps": [["work/pin"], ["work/cooldown", "work/npm-ci"], ["work/tokens"]],
    "path": [
        part("work/pin", "Pin strcase-utils to 4.1.2", "done"),
        part(
            "work/cooldown",
            "Hold new releases for seven days",
            "working",
            holder="builder",
            latest={"sender": "reviewer", "text": "Approved #504.", "at": None},
        ),
        part("work/npm-ci", "Switch the nightly build to npm ci", "open"),
        part("work/tokens", "Rotate the CI tokens", "waiting", waiting_on=["work/npm-ci"]),
    ],
}


def plain(lines) -> str:
    console = Console(width=200, record=True, color_system=None)
    for line in lines:
        console.print(line)
    return console.export_text()


def test_states_match_the_contract():
    assert CONTRACT["part_states"] == epics.PART_STATES
    assert CONTRACT["waiting_kinds"] == epics.WAITING_KINDS
    assert set(epics.STATE_MARK) == set(epics.PART_STATES)


def test_an_epic_draws_its_parts_in_path_order_with_side_by_side_steps():
    text = plain(epics.epic_lines(EPIC))
    assert "1 of 4 parts are done. @builder leads it." in text
    # Each part is two lines: its step, mark and title, then where it stands.
    lines = [ln.strip() for ln in text.splitlines()[1:]]
    assert lines[0] == "1 ✓ Pin strcase-utils to 4.1.2"
    assert lines[1] == "Done  work/pin"
    assert lines[2] == "2 ● Hold new releases for seven days"
    assert lines[4] == "2 ○ Switch the nightly build to npm ci"
    assert lines[7] == "Waits on Switch the nightly build to npm ci  work/tokens"
    # The latest line shows only where it's asked for.
    assert "Approved #504." not in text
    assert "@reviewer: Approved #504." in plain(epics.epic_lines(EPIC, latest=True))


def test_where_a_part_stands_is_a_sentence():
    assert epics.where_it_stands(part("k", "t", "open")) == "Nobody has it yet"
    assert epics.where_it_stands(part("k", "t", "working", holder="ana")) == "@ana is on it"
    assert epics.where_it_stands(part("k", "t", "blocked", blocked_by="CI")) == "Blocked: CI"


def test_the_list_beside_the_tree_leaves_out_what_the_tree_drew():
    assert epics.epic_parts({"epics": [EPIC], "tasks": []}) == {
        "work/advisory",
        "work/pin",
        "work/cooldown",
        "work/npm-ci",
        "work/tokens",
    }
    assert epics.epic_parts(None) == set()


def test_a_waiting_item_says_who_asked_where_and_which_epic():
    line = plain(
        [
            epics.waiting_line(
                WaitingItem.from_dict(
                    {
                        "kind": "ask",
                        "key": "work/cooldown",
                        "title": "Hold new releases for seven days",
                        "epic_title": "Respond to SC-2026-0419",
                        "sender": "builder",
                        "text": "Take 4.1.5 now, or hold it for seven days?",
                        "count": 2,
                    }
                )
            )
        ]
    )
    assert '@builder asked you in "Hold new releases for seven days" (2 messages).' in line
    assert 'It\'s part of "Respond to SC-2026-0419".' in line
    assert "Take 4.1.5 now" in line
