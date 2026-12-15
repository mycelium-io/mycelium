# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The reducer: one place that orders, dedupes and folds what arrives."""

from __future__ import annotations

from datetime import timedelta

from mycelium.tui.state import events as ev
from mycelium.tui.state.model import (
    Activity,
    Episode,
    Handle,
    MessageId,
    MessageThread,
    Reaction,
    Replies,
    RoomName,
    RoomSettings,
)
from mycelium.tui.state.room import RoomState, Status, draft_taken, reduce
from tests.tui.conftest import ROOM, at, said, the


def loaded(*entries, threads=()) -> RoomState:  # noqa: ANN001, ANN002
    return reduce(
        RoomState(ROOM),
        ev.Loaded(ROOM, tuple(entries), (), (), tuple(threads), RoomSettings()),
    )


def test_entries_are_ordered_by_time_and_kept_once() -> None:
    state = loaded(said("b", 2), said("a", 1))
    state = reduce(state, ev.Arrived(said("c", 0)))
    state = reduce(state, ev.Arrived(said("a", 1, text="echo")))
    assert [e.id for e in state.entries] == ["c", "a", "b"]
    assert the(state, "a").text == "hi"  # the first copy is kept
    assert state.status is Status.READY


def test_a_load_for_another_room_is_ignored() -> None:
    state = RoomState(ROOM)
    other = ev.Loaded(RoomName("elsewhere"), (said("a", 1),), (), (), (), RoomSettings())
    assert reduce(state, other) is state


def test_reactions_fold_in_and_out_by_either_id() -> None:
    state = loaded(said("a", 1))
    on = ev.Reacted(MessageId("a"), None, "👍", Handle("bo"), on=True)
    state = reduce(reduce(state, on), ev.Reacted(MessageId("a"), None, "👍", Handle("cy"), on=True))
    assert the(state, "a").reactions == (Reaction("👍", (Handle("bo"), Handle("cy"))),)
    state = reduce(state, ev.Reacted(MessageId("a"), None, "👍", Handle("bo"), on=False))
    state = reduce(state, ev.Reacted(MessageId("a"), None, "👍", Handle("cy"), on=False))
    assert the(state, "a").reactions == ()


def test_only_the_sender_can_edit_their_message() -> None:
    state = loaded(said("a", 1, sender="ana"))
    assert reduce(state, ev.Amended("a", Handle("bo"), "nope")) is state
    state = reduce(state, ev.Amended("a", Handle("ana"), "fixed"))
    edited = the(state, "a")
    assert (edited.text, edited.edited) == ("fixed", True)


def test_a_message_read_from_history_takes_its_edit() -> None:
    """History knows a message only by its read id; the edit names the wire id
    it was sent with, and the read id beside it, so it still lands."""
    state = loaded(said("read-a", 1, sender="ana"))
    assert reduce(state, ev.Amended("wire-a", Handle("ana"), "fixed")) is state
    state = reduce(state, ev.Amended("wire-a", Handle("ana"), "fixed", "read-a"))
    edited = the(state, "read-a")
    assert (edited.text, edited.edited) == ("fixed", True)
    assert len([e for e in state.entries if getattr(e, "text", None) is not None]) == 1


def test_a_reply_moves_its_message_thread_on() -> None:
    thread = MessageThread("threads/x", Episode("ep"), "X", MessageId("a"), Replies(1))
    state = loaded(said("a", 1), threads=[thread])
    state = reduce(
        state, ev.Arrived(said("r", 2, sender="bo", text="\n  first line\nmore", episode="ep"))
    )
    replies = state.message_threads[Episode("ep")].replies
    assert (replies.count, replies.last, replies.repliers) == (2, "first line", (Handle("bo"),))


def test_working_ends_when_they_speak_or_their_time_runs_out() -> None:
    state = loaded()
    busy = Activity(Handle("bo"), None, at(0), at(0) + timedelta(seconds=90))
    state = reduce(state, ev.Working(busy))
    assert [a.handle for a in state.responding(at(2))] == []  # 90 s are up
    assert [a.handle for a in state.responding(at(0))] == ["bo"]
    state = reduce(state, ev.Arrived(said("m", 0, sender="bo")))
    assert state.working == {}


def test_a_failed_send_hands_the_draft_back_once() -> None:
    state = reduce(loaded(), ev.SendFailed("the hub answered 500", "my words"))
    assert state.returned_draft == "my words"
    assert state.problem == "Not sent: the hub answered 500"
    assert draft_taken(state).returned_draft is None
