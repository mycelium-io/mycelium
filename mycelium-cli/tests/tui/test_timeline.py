# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's chat follows the app's channel rules (`components/event-stream.tsx`)."""

from __future__ import annotations

import json
from pathlib import Path

from mycelium.message_format import RAISE_UP_TYPES
from mycelium.tui.state import events as ev
from mycelium.tui.state import timeline
from mycelium.tui.state.model import (
    Episode,
    Handle,
    MessageId,
    MessageThread,
    Raised,
    RoomSettings,
)
from mycelium.tui.state.room import RoomState, reduce
from tests.tui.conftest import ROOM, at, notice, ping, said

THREAD = "urn:mycelium:episode:acme:t1"


def rows(*entries, threads=(), settings=None):  # noqa: ANN001, ANN002, ANN202
    state = reduce(
        RoomState(ROOM),
        ev.Loaded(ROOM, tuple(entries), (), (), tuple(threads), settings or RoomSettings()),
    )
    return timeline.room_rows(state)


def kinds(drawn) -> list[str]:  # noqa: ANN001
    return [type(r).__name__ for r in drawn]


def test_a_threads_prose_stays_in_its_thread() -> None:
    drawn = rows(said("a", 1), said("t", 2, episode=THREAD))
    assert [r.id for r in drawn] == ["a"]


def test_a_run_of_pings_is_one_line_quoting_the_newest_message() -> None:
    drawn = rows(
        said("m1", 1, text="first", episode=THREAD),
        said("m2", 2, sender="cy", text="\nsecond\nmore", episode=THREAD),
        ping("p1", 1, THREAD, "m1"),
        ping("p2", 2, THREAD, "m2"),
    )
    (line,) = drawn
    assert isinstance(line, timeline.PingRow)
    assert (line.id, line.sender, line.quote, line.count) == ("p2", "cy", "second", 2)


def test_a_ping_with_nothing_loaded_to_quote_draws_nothing() -> None:
    assert rows(ping("p1", 1, THREAD, "gone")) == []


def test_a_message_threads_pings_hang_under_the_message_instead() -> None:
    thread = MessageThread("threads/x", Episode(THREAD), "X", MessageId("a"))
    drawn = rows(
        said("a", 1), said("r", 2, episode=THREAD), ping("p", 2, THREAD, "r"), threads=[thread]
    )
    assert kinds(drawn) == ["MessageRow"]
    assert drawn[0].thread == thread


def test_board_moves_shown_are_the_rooms_choice() -> None:
    entries = (notice("f", 1, "filed"), notice("c", 2, "claimed"), notice("r", 3, "resolved"))
    assert [r.id for r in rows(*entries)] == ["f", "r"]
    chosen = RoomSettings(board_moves=frozenset({"claimed"}))
    assert [r.id for r in rows(*entries, settings=chosen)] == ["c"]


def test_a_pull_request_shows_only_opened_merged_and_ci_red() -> None:
    changes = ("opened", "approved", "ci_failed", "ci_passed", "merged", "closed")
    entries = [notice(c, i, "upstream", change=c) for i, c in enumerate(changes)]
    assert [r.id for r in rows(*entries)] == ["opened", "ci_failed", "merged"]


def test_the_verifiers_check_is_never_a_row() -> None:
    everything = RoomSettings(board_moves=frozenset({"check", "filed"}))
    assert rows(notice("v", 1, "check"), settings=everything) == []


def test_raised_coordination_is_a_row() -> None:
    joined = Raised(MessageId("j"), at(1), "coordination_join", Handle("bo"), "bo joined")
    assert kinds(rows(joined)) == ["RaisedRow"]


def test_the_raise_up_list_is_the_contracts() -> None:
    contract = Path(__file__).resolve().parents[3] / "contracts" / "channel-surface.json"
    assert frozenset(json.loads(contract.read_text())["raise_up_types"]) == RAISE_UP_TYPES


def test_a_senders_run_continues_without_their_name() -> None:
    drawn = rows(said("a", 1), said("b", 2), said("c", 3, sender="bo"))
    assert [r.continued for r in drawn] == [False, True, False]


def test_a_threads_view_is_its_messages() -> None:
    state = reduce(
        RoomState(ROOM),
        ev.Loaded(ROOM, (said("a", 1), said("t", 2, episode=THREAD)), (), (), (), RoomSettings()),
    )
    assert [r.id for r in timeline.thread_rows(state, Episode(THREAD))] == ["t"]


def test_a_message_thread_opens_with_the_message_it_was_started_from() -> None:
    thread = MessageThread("threads/x", Episode(THREAD), "X", MessageId("a"))
    state = reduce(
        RoomState(ROOM),
        ev.Loaded(
            ROOM,
            (said("a", 1), said("r", 2, sender="bo", episode=THREAD)),
            (),
            (),
            (thread,),
            RoomSettings(),
        ),
    )
    drawn = timeline.thread_rows(state, Episode(THREAD))
    assert [r.id for r in drawn] == ["a", "r"]
    first = drawn[0]
    assert isinstance(first, timeline.MessageRow)
    assert first.thread is None  # its own thread line isn't drawn inside the thread
