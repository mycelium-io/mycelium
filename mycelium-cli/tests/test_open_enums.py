# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A CLI reads a board state or kind a later hub adds, instead of failing.

The hub publishes the values a response can carry as "one of these, or any
string" (``fastapi-backend/app/open_enums.py``), so the client generated from
today's ``openapi.json`` parses a known value to its enum and hands an unknown
one back as a plain string.
"""

from __future__ import annotations

import pytest

from mycelium.board import tasks
from mycelium_backend_client import Client
from mycelium_backend_client.api.board import read_board_api_rooms_room_name_board_get
from mycelium_backend_client.models import (
    BoardEpicState,
    BoardPartState,
    BoardRead,
    WaitingItemKind,
)
from tests.conftest import install_stand_in_hub

ROOM = "atlas"


def _row(state: str) -> dict:
    return {
        "key": "work/pin-strcase-utils",
        "title": "Pin strcase-utils to 4.1.2",
        "state": state,
        "done": 0,
        "total": 1,
    }


def _board(epic_state: str, part_state: str) -> dict:
    part = {"key": "work/menu", "title": "Print the menu", "state": part_state}
    return {"epics": [_row(epic_state)], "tasks": [part]}


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch):
    return install_stand_in_hub(monkeypatch)


def test_a_board_state_this_cli_has_never_seen_is_read_as_text(hub) -> None:
    hub.answer = lambda _request: _row("reviewing")
    row = tasks.read_row(Client(base_url="http://hub"), ROOM, "work/pin-strcase-utils")
    assert row.state == "reviewing"

    hub.answer = lambda _request: _board("reviewing", "parked")
    board = read_board_api_rooms_room_name_board_get.sync(
        ROOM, client=Client(base_url="http://hub")
    )
    assert isinstance(board, BoardRead)
    assert board.epics[0].state == "reviewing"
    assert board.tasks[0].state == "parked"


def test_a_known_board_state_is_still_its_enum(hub) -> None:
    hub.answer = lambda _request: _board("working", "done")
    board = read_board_api_rooms_room_name_board_get.sync(
        ROOM, client=Client(base_url="http://hub")
    )
    assert isinstance(board, BoardRead)
    assert board.epics[0].state is BoardEpicState.WORKING
    assert board.tasks[0].state is BoardPartState.DONE


def test_a_waiting_kind_this_cli_has_never_seen_is_read_as_text(hub) -> None:
    hub.answer = lambda _request: {
        "handle": "design",
        "items": [{"kind": "nudge", "ask_kind": "rank"}, {"kind": "turn"}],
    }
    waiting = tasks.waiting_on(Client(base_url="http://hub"), ROOM, "design")
    first, second = waiting.items
    assert first.kind == "nudge"
    assert first.ask_kind == "rank"
    assert second.kind is WaitingItemKind.TURN
    # And it goes back out as it came in.
    assert first.to_dict()["kind"] == "nudge"
