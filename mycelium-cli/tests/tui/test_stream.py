# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The stream: what becomes a line, what folds, the lanes, how it's drawn, and
the peek that shows it."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta
from typing import Any
from uuid import uuid4

from rich.text import Text

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import frames, reads
from mycelium.tui.render import stream as drawn
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state import stream
from mycelium.tui.state.model import (
    Episode,
    Handle,
    MemoryKey,
    MessageId,
    Notice,
    Raised,
    RoomSettings,
    Saved,
)
from mycelium.tui.state.navigation import Peek
from mycelium_backend_client.models.message_read import MessageRead
from tests.tui.conftest import ROOM, T0, at, notice, ping, said

T1, T2 = "urn:mycelium:episode:acme:t1", "urn:mycelium:episode:acme:t2"


def saved(ident: str, minutes: int, key: str, by: str = "ana") -> Saved:
    return Saved(MessageId(ident), at(minutes), MemoryKey(key), Handle(by))


def knowledge(content: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": "k1",
        "sender_handle": "system",
        "message_type": "envelope_knowledge",
        "content": json.dumps(content),
        "created_at": T0.isoformat(),
    }


# ── Off the wire


def test_a_memory_write_is_saved_by_who_wrote_it() -> None:
    frame = knowledge(
        {
            "content": "memory updated → notes/plan",
            "envelope": {"payload": {"data": {"key": "notes/plan", "updated_by": "@bo"}}},
        }
    )
    assert frames.frame(frame, ROOM, T0) == Saved(
        MessageId("k1"), T0, MemoryKey("notes/plan"), Handle("bo")
    )


def test_a_write_with_no_data_is_read_from_its_text_and_other_text_is_not() -> None:
    named = frames.frame(knowledge({"content": "memory updated → notes/plan"}), ROOM, T0)
    assert named == Saved(MessageId("k1"), T0, MemoryKey("notes/plan"))
    assert frames.frame(knowledge({"content": "something else"}), ROOM, T0) is None


def message_read(message_type: str, content: str) -> MessageRead:
    return MessageRead(uuid4(), "ana", message_type, content, T0)


def test_a_history_read_keeps_what_was_said_and_leaves_records_to_the_wire() -> None:
    kept = reads.talk(
        [
            message_read("broadcast", "hello"),
            message_read("envelope_exchange", "a reply"),
            message_read("envelope_knowledge", '{"content": "memory updated → notes/plan"}'),
            message_read("envelope_commit", "{}"),
        ],
        ROOM,
    )
    assert [s.text for s in kept] == ["hello", "a reply"]


# ── What becomes a line


def test_only_what_happened_becomes_a_line() -> None:
    entries = [
        said("m1", 0, text="hi"),
        said("m2", 1, text="  "),
        ping("p1", 2, T1, "m1"),
        Raised(MessageId("r1"), at(3), "coordination_join", Handle("bo"), "bo joined"),
        notice("n1", 4, "floor"),
        notice("n2", 5, "claimed"),
        notice("n3", 6, "upstream", change="merged"),
        saved("s1", 7, "work/x"),
        saved("s2", 8, "notes/plan"),
    ]
    kinds = [(line.event.id, line.event.kind) for line in stream.stream(entries)]
    assert kinds == [
        ("m1", stream.Kind.MESSAGE),
        ("n2", stream.Kind.BOARD),
        ("n3", stream.Kind.GITHUB),
        # A board row's save is its notice's news; any other save is a line.
        ("s2", stream.Kind.SAVED),
    ]


def test_the_same_change_by_the_same_person_in_a_minute_folds() -> None:
    first = saved("s1", 0, "notes/a")
    entries = [
        first,
        saved("s2", 0, "notes/b"),
        saved("s3", 0, "notes/c", by="bo"),
        saved("s4", 2, "notes/d", by="bo"),
        said("m1", 2, text="one"),
        said("m2", 2, text="two"),
    ]
    lines = stream.stream(entries)
    assert [(line.event.id, len(line.more)) for line in lines] == [
        ("s1", 1),
        ("s3", 0),
        ("s4", 0),
        ("m1", 0),
        ("m2", 0),
    ]
    assert stream.stream(entries, last=2) == lines[-2:]


def lines_in(*episodes: str | None) -> tuple[stream.Line, ...]:
    return stream.stream([said(f"m{i}", i, episode=e) for i, e in enumerate(episodes)])


def test_a_column_is_used_again_once_its_thread_has_ended() -> None:
    laid = stream.lanes(lines_in(T1, T2, T1, None, T1 + "x", T1 + "x"), 8)
    assert [(lane.episode, lane.column, lane.first, lane.last) for lane in laid] == [
        (T1, 0, 0, 2),
        (T2, 1, 1, 1),
        (T1 + "x", 0, 4, 5),
    ]


def test_threads_running_at_once_never_share_a_color() -> None:
    laid = stream.lanes(lines_in(T1, T2, T1, T2), 1)
    # One color: both get it, as there's no other.
    assert {lane.color for lane in laid} == {0}
    two = [
        e for e in (T1, T2, *(f"{T1}{n}" for n in range(40))) if stream.color_of(Episode(e), 2) == 0
    ][:2]
    laid = stream.lanes(lines_in(*two, *two), 2)
    assert sorted(lane.color for lane in laid) == [0, 1]


# ── Drawn


def plain(line: Any) -> str:  # noqa: ANN401
    assert isinstance(line.drawn, Text)
    return line.drawn.plain


def test_each_event_is_one_line_under_its_day() -> None:
    lines = stream.stream(
        [
            said("m0", -60 * 24, text="**yesterday**\nmore"),
            said("m1", 0, sender="bo", text="in a thread", episode=T1),
            Notice(MessageId("n1"), at(1), "claimed", "work/x", "Fix it", by=Handle("bo")),
            saved("s1", 2, "notes/plan"),
        ]
    )
    shown = drawn.lines(
        lines, DARK, T0 + timedelta(minutes=5), title_of=lambda e: "Pin the strcase-utils version"
    )
    words = [plain(line) for line in shown[1:]]
    assert words[0] == "Yesterday"
    assert words[1].endswith("@ana yesterday")
    assert words[2] == "Today"
    assert words[3].endswith("● Pin the strcase-u… @bo in a thread")
    # The thread's lane ends on its last line, so none runs past the notice.
    assert words[4].endswith("   ◆ Claimed Fix it  by @bo")
    assert words[5].endswith("saved notes/plan  by @ana")
    # Every line is one line: cut short, never wrapped.
    events = [line for line in shown if line.selectable]
    assert all(isinstance(line.drawn, Text) and line.drawn.no_wrap for line in events)


def test_enter_goes_where_the_line_happened() -> None:
    lines = stream.stream(
        [
            said("m1", 0),
            said("m2", 1, episode=T1),
            Notice(MessageId("n1"), at(2), "claimed", "work/x", "X", episode=Episode(T1)),
            saved("s1", 3, "notes/plan"),
        ]
    )
    shown = [
        line for line in drawn.lines(lines, DARK, T0, title_of=lambda e: None) if line.selectable
    ]
    assert shown[0].message == "m1"
    assert shown[0].episode is None
    assert shown[1].episode == T1
    assert shown[2].episode == T1
    assert shown[2].names == "work/x"
    assert shown[3].memory == "notes/plan"


def test_a_conductor_post_shows_its_line() -> None:
    post = said("m1", 0, sender="conductor", text="the members' prompt", episode=T1)
    lines = stream.stream([replace(post, conductor="review done · 3 steps")])
    assert plain(drawn.lines(lines, DARK, T0, title_of=lambda e: None)[-1]).endswith(
        "review done · 3 steps"
    )


def test_an_empty_room_says_so() -> None:
    shown = drawn.lines((), DARK, T0, title_of=lambda e: None)
    assert plain(shown[-1]) == "Nothing has happened here yet."


# ── The peek


class Quiet:
    """A session with a room that's said a little."""

    handle = Handle("sam")

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        chat = (
            said("m1", 0, text="first"),
            said("m2", 1, text="second"),
            said("m3", 2, text="third"),
        )
        return ev.Loaded(room, chat, (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None


async def test_the_stream_opens_on_its_newest_line_and_follows_new_ones() -> None:
    app = MyceliumApp(Quiet(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+x", "s")
        await pilot.pause()
        peek = app.window.peek
        assert app.trail.peek is Peek.STREAM
        assert peek.has_focus
        assert peek.chosen == "m3"
        app.dispatch(ev.Arrived(said("m4", 3, text="fourth")))
        await pilot.pause()
        assert peek.chosen == "m4"
        # Moved up, it stays where it was as lines arrive.
        await pilot.press("up")
        app.dispatch(ev.Arrived(said("m5", 4, text="fifth")))
        await pilot.pause()
        assert peek.chosen == "m3"


async def test_enter_on_a_message_in_the_room_puts_the_chats_cursor_on_it() -> None:
    app = MyceliumApp(Quiet(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("ctrl+x", "s", "up", "up", "enter")
        await pilot.pause()
        await pilot.pause()
        timeline = app.window.timeline
        assert timeline.cursor is not None
        assert timeline.views[timeline.cursor].row.id == "m1"
        # The stream stays open beside the chat.
        assert app.trail.peek is Peek.STREAM
