# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a room's chat can show, against ``contracts/chat-events.json``.

The point of the contract is that no kind of event can skip the room's
setting: everything the hub can raise into a room is either a kind a room
turns on or off, or named as never a chat line, with why. These tests read
the hub's own closed sets, so adding a notice, a pull-request change or a
run outcome without a line in the contract fails here.
"""

import json
from pathlib import Path

from app.routes import memory as memory_routes
from app.routes import sessions
from app.schemas import MessageType
from app.services import activity, chat_events, interrupts, message_format, schedules
from app.services.message_models import Kind

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "chat-events.json").read_text(
        encoding="utf-8"
    )
)
KINDS = [k for g in CONTRACT["groups"] for k in g["kinds"]]


def _from(source: str) -> set[str]:
    """Every wire value a kind's ``from`` names for ``source``."""
    out: set[str] = set()
    for kind in KINDS:
        named = kind["from"].get(source)
        if isinstance(named, list):
            out |= set(named)
        elif isinstance(named, str):
            out.add(named)
    return out


def test_the_hubs_kinds_are_the_contracts() -> None:
    ours = [(k.id, k.group, list(k.values), k.default) for k in chat_events.KINDS]
    theirs = [
        (k["id"], g["id"], k["values"], k["default"])
        for g in CONTRACT["groups"]
        for k in g["kinds"]
    ]
    assert ours == theirs
    assert CONTRACT["setting"] == chat_events.SETTING


def test_the_retired_settings_map_as_the_contract_says() -> None:
    legacy = CONTRACT["legacy"]
    for setting, by_option in chat_events.RETIRED_SETS.items():
        assert legacy[setting]["kinds_by_option"] == by_option
    for setting, kind in chat_events.RETIRED_CHOICES.items():
        assert legacy[setting]["kind"] == kind
    assert set(legacy) == set(chat_events.RETIRED)


def test_every_board_notice_is_a_kind_or_named_as_never_in_chat() -> None:
    # A pull request's notice is `upstream`, covered by its changes below.
    raised = set(message_format.NOTICE_SUBKINDS) - {"upstream"}
    covered = _from("notice") | set(CONTRACT["not_in_chat"]["notice"])
    assert raised - covered == set(), "a notice the hub raises has no line in chat-events.json"
    assert covered - raised == set(), "chat-events.json names a notice the hub no longer raises"


def test_every_pull_request_change_is_a_kind() -> None:
    assert _from("upstream") == set(message_format.UPSTREAM_CHANGES)


def test_every_run_outcome_is_a_kind() -> None:
    assert _from("commit") == set(message_format.VALID_SUBKINDS[Kind.commit])


def test_every_frame_the_hub_raises_is_a_kind_or_named_as_never_in_chat() -> None:
    raised = {
        MessageType.COORDINATION_JOIN.value,
        sessions.LEAVE_TYPE,
        activity.ACTIVITY_TYPE,
        interrupts.INTERRUPTED_TYPE,
        memory_routes.MEMORY_CHANGED_TYPE,
        schedules.EVENT_TYPE,
    }
    covered = _from("frame") | set(CONTRACT["not_in_chat"]["frame"])
    assert raised - covered == set()
    assert covered - raised == set()


def test_folded_message_kinds_are_the_hubs() -> None:
    folded = set(CONTRACT["not_in_chat"]["exchange"])
    assert folded <= set(message_format.VALID_SUBKINDS[Kind.exchange])


def test_every_never_in_chat_line_says_why() -> None:
    for reasons in CONTRACT["not_in_chat"].values():
        for why in reasons.values():
            assert isinstance(why, str) and why.strip()
