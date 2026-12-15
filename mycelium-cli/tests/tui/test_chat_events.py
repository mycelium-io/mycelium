# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every kind of event in ``contracts/chat-events.json`` gets a line in the
room's chat when the room has it on, and none when it's off: memories saved,
members joining and leaving, runs starting and ending, as well as the board,
threads and pull requests. A memory's line says who saved what, and enter on
it opens the memory."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import frames
from mycelium.tui.render import rows as drawing
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state import timeline
from mycelium.tui.state.chat_events import kinds
from mycelium.tui.state.chat_events.shown import kind_of
from mycelium.tui.state.message_menu import Points
from mycelium.tui.state.model import (
    Entry,
    Episode,
    Handle,
    MemoryKey,
    MessageId,
    Notice,
    Ping,
    Raised,
    RoomSettings,
    Said,
    Saved,
)
from mycelium.tui.state.notice_menu import saved_targets
from mycelium.tui.state.room import RoomState, reduce
from mycelium.tui.ui.screens.message import MessageScreen
from tests.tui.conftest import ROOM, T0, at
from tests.tui.test_frames import exchange
from tests.tui.test_stream import knowledge

CONTRACTS = Path(__file__).resolve().parents[3] / "contracts"
CONTRACT = json.loads((CONTRACTS / "chat-events.json").read_text("utf-8"))
GROUPS = {g["id"]: g for g in CONTRACT["groups"]}
KINDS = {k["id"]: k for g in CONTRACT["groups"] for k in g["kinds"]}
THREAD = f"urn:mycelium:episode:{ROOM}:t1"


# ── The TUI's copy of the contract


def test_every_kind_takes_the_contracts_values_and_default() -> None:
    assert dict(kinds.VALUES) == {k: frozenset(kind["values"]) for k, kind in KINDS.items()}
    assert dict(kinds.DEFAULTS) == {k: kind["default"] for k, kind in KINDS.items()}
    assert CONTRACT["setting"] == kinds.SETTING


def test_the_memory_saves_with_no_line_are_the_contracts() -> None:
    assert set(kinds.MEMORY_NOT_IN_CHAT) == set(CONTRACT["not_in_chat"]["memory_prefixes"])


def _from(source: str, value: Any, n: int) -> list[Entry]:  # noqa: ANN401
    """The entries a kind's ``from`` names, as the TUI holds them."""
    ident, when = MessageId(f"e{n}"), at(n)
    match source:
        case "notice":
            return [Notice(ident, when, value, "work/x", "X")]
        case "upstream":
            return [Notice(ident, when, "upstream", "work/x", "X", change=value)]
        case "ping":
            return [Ping(ident, when, Episode(THREAD), Handle("bo"), None)]
        case "memory":
            key = {"setting": "settings/chat-events", "upload": "uploads/plan.png"}
            created = value == "created"
            return [Saved(ident, when, MemoryKey(key.get(value, "notes/plan")), created=created)]
        case "frame":
            return [Raised(ident, when, value, Handle("bo"), "bo")]
        case "run":
            return [Said(ident, Handle("conductor"), when, "Starting", opens_run=value == "open")]
        case "commit":
            # Every way a run ends is the one line, whatever the commit's subkind.
            return [Raised(ident, when, "coordination_consensus", Handle("bo"), "Agreed")]
    raise AssertionError(source)


@pytest.mark.parametrize("kind", list(KINDS))
def test_each_kind_is_what_its_wire_event_is_read_as(kind: str) -> None:
    ((source, value),) = KINDS[kind]["from"].items()
    for entry in _from(source, value, 1):
        assert kind_of(entry) == kind


@pytest.mark.parametrize("prefix", list(CONTRACT["not_in_chat"]["memory_prefixes"]))
def test_a_save_the_contract_leaves_out_is_no_kind_and_no_line(prefix: str) -> None:
    saved = Saved(MessageId("s"), T0, MemoryKey(f"{prefix}x"), Handle("bo"), created=True)
    assert kind_of(saved) is None
    assert rows(saved) == []


# ── The chat follows the room's choice


def rows(*entries: Entry, settings: RoomSettings | None = None) -> list[timeline.Row]:
    state = reduce(
        RoomState(ROOM), ev.Loaded(ROOM, tuple(entries), (), (), (), settings or RoomSettings())
    )
    return [r for r in timeline.room_rows(state) if not isinstance(r, timeline.DayRow)]


#: A message for a thread's ping to quote, so it has something to draw.
QUOTED = Said(MessageId("q"), Handle("bo"), at(0), "in the thread", Episode(THREAD))


@pytest.mark.parametrize("kind", list(KINDS))
def test_a_kind_on_gets_a_line_and_off_gets_none(kind: str) -> None:
    ((source, value),) = KINDS[kind]["from"].items()
    (entry,) = _from(source, value, 1)
    if isinstance(entry, Ping):
        entry = Ping(entry.id, entry.at, entry.episode, entry.sender, QUOTED.id)
    on = "each" if kind == "thread-message" else "on"
    assert [r.id for r in rows(QUOTED, entry, settings=RoomSettings({kind: on}))] == [entry.id]
    assert rows(QUOTED, entry, settings=RoomSettings({kind: "off"})) == []


def test_by_default_a_new_memory_and_a_file_show_and_a_version_and_a_setting_dont() -> None:
    entries = [
        Saved(MessageId("new"), at(1), MemoryKey("notes/plan"), created=True),
        Saved(MessageId("again"), at(2), MemoryKey("notes/plan"), version=2),
        Saved(MessageId("file"), at(3), MemoryKey("uploads/plan.png"), created=True),
        Saved(MessageId("setting"), at(4), MemoryKey("settings/chat-events")),
    ]
    drawn = rows(*entries)
    assert [r.id for r in drawn] == ["new", "file"]
    assert [r.kind for r in drawn if isinstance(r, timeline.SavedRow)] == [
        "memory-created",
        "file-uploaded",
    ]


def test_a_run_opening_shows_by_default_and_not_with_run_started_off() -> None:
    opening = Said(MessageId("o"), Handle("conductor"), at(1), "Review", opens_run=True)
    plain = Said(MessageId("p"), Handle("ana"), at(2), "hi")
    assert [r.id for r in rows(opening, plain)] == ["o", "p"]
    off = RoomSettings({"run-started": "off"})
    # Turning runs off never hides what anyone said.
    assert [r.id for r in rows(opening, plain, settings=off)] == ["p"]


# ── Off the wire


def test_a_save_made_over_no_version_made_the_memory_and_is_named_by_its_first_line() -> None:
    data = {
        "key": "notes/plan",
        "content": "\n---\n## The plan\nShip it.",
        "version": 1,
        "base_version": None,
        "updated_by": "bo",
    }
    got = frames.frame(knowledge({"envelope": {"payload": {"data": data}}}), ROOM, T0)
    assert got == Saved(
        MessageId("k1"), T0, MemoryKey("notes/plan"), Handle("bo"), True, 1, "The plan"
    )
    again = frames.frame(
        knowledge({"envelope": {"payload": {"data": {**data, "version": 2, "base_version": 1}}}}),
        ROOM,
        T0,
    )
    assert isinstance(again, Saved) and not again.created and again.version == 2


def test_a_save_that_doesnt_say_its_base_isnt_taken_for_new() -> None:
    data = {"key": "notes/plan", "updated_by": "bo"}
    got = frames.frame(knowledge({"envelope": {"payload": {"data": data}}}), ROOM, T0)
    assert isinstance(got, Saved) and not got.created and got.title is None


MEMORY_TITLE = json.loads((CONTRACTS / "memory-title.json").read_text("utf-8"))


@pytest.mark.parametrize(
    "case",
    [
        c
        for c in MEMORY_TITLE["cases"]
        if not (isinstance(c["value"], dict) and "title" in c["value"])
    ],
    ids=lambda c: c["about"],
)
def test_a_memorys_title_is_its_first_line_as_the_contract_names_it(case: dict[str, Any]) -> None:
    # A save carries the memory's text; with none, the line names the key.
    text = case.get("content_text") or ""
    assert (frames.title_of(text) or case["key"]) == case["title"]


def test_a_member_leaving_is_a_raised_line() -> None:
    left = {
        "type": "coordination_leave",
        "message_type": "coordination_leave",
        "agent_handle": "bo",
        "sender_handle": "system",
        "created_at": T0.isoformat(),
    }
    got = frames.frame(left, ROOM, T0)
    assert isinstance(got, Raised) and got.type == "coordination_leave" and got.text == "bo left"
    assert frames.frame({**left, "agent_handle": None}, ROOM, T0) is None


def test_a_conductor_post_that_opens_its_run_says_so() -> None:
    def post(event: str) -> Entry | None:
        payload = {"type": "message", "data": {"conductor": {"event": event}}}
        got = frames.frame(exchange(payload, content={"content": "Review of #12"}), ROOM, T0)
        assert isinstance(got, Said)
        return got

    opening, step = post("open"), post("step")
    assert isinstance(opening, Said) and opening.opens_run
    assert isinstance(step, Said) and not step.opens_run


# ── Drawn


def line(saved: Saved, kind: str) -> str:
    console = Console(width=120, color_system=None)
    row = timeline.SavedRow(saved, kind)
    drawn = console.render_lines(drawing.saved(row, drawing.Look(DARK)), pad=False)
    return " ".join("".join(s.text for s in segs).strip() for segs in drawn)


@pytest.mark.parametrize(
    ("saved", "kind", "says"),
    [
        (
            Saved(MessageId("s"), T0, MemoryKey("context/refunds"), Handle("bo"), title="Refunds"),
            "memory-created",
            "@bo saved a new memory Refunds · context/refunds",
        ),
        (
            Saved(MessageId("s"), T0, MemoryKey("context/refunds"), Handle("bo"), version=3),
            "memory-updated",
            "@bo saved version 3 context/refunds",
        ),
        (
            Saved(MessageId("s"), T0, MemoryKey("context/refunds")),
            "memory-updated",
            "saved a new version context/refunds",
        ),
        (
            Saved(MessageId("s"), T0, MemoryKey("uploads/plan.png"), Handle("ana")),
            "file-uploaded",
            "@ana added a file plan.png · uploads/plan.png",
        ),
        (
            Saved(MessageId("s"), T0, MemoryKey("settings/chat-events"), Handle("ana")),
            "setting-changed",
            "@ana changed a setting chat-events · settings/chat-events",
        ),
    ],
)
def test_a_memorys_line_says_who_saved_what(saved: Saved, kind: str, says: str) -> None:
    assert line(saved, kind).endswith(says)


def test_a_member_leaving_is_marked_apart_from_one_joining() -> None:
    console = Console(width=80, color_system=None)

    def drawn(kind: str, text: str) -> str:
        row = timeline.RaisedRow(Raised(MessageId("r"), T0, kind, Handle("bo"), text))
        segs = console.render_lines(drawing.raised(row, drawing.Look(DARK)), pad=False)[0]
        return "".join(s.text for s in segs)

    assert "- bo left" in drawn("coordination_leave", "bo left")
    assert "+ bo joined" in drawn("coordination_join", "bo joined")


def test_a_memorys_line_opens_the_memory_then_who_saved_it() -> None:
    saved = Saved(MessageId("s"), T0, MemoryKey("context/refunds"), Handle("bo"), title="Refunds")
    assert [(t.points, t.value) for t in saved_targets(saved)] == [
        (Points.MEMORY, "context/refunds"),
        (Points.MEMBER, "bo"),
    ]
    by_the_hub = Saved(MessageId("s"), T0, MemoryKey("context/refunds"), Handle("system"))
    assert [t.points for t in saved_targets(by_the_hub)] == [Points.MEMORY]


class Room:
    handle = Handle("sam")

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        saved = Saved(
            MessageId("s"), T0, MemoryKey("context/refunds"), Handle("bo"), True, 1, "Refunds"
        )
        return ev.Loaded(room, (saved,), (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None


async def test_enter_on_a_memorys_line_opens_its_page(monkeypatch: pytest.MonkeyPatch) -> None:
    tui = MyceliumApp(Room(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    pages: list[str | None] = []
    monkeypatch.setattr(tui, "read_page", pages.append)
    async with tui.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await pilot.press("up", "enter")
        await pilot.pause()
        assert isinstance(tui.screen, MessageScreen)
        assert tui.screen.actions == []
        await pilot.press("enter")
        await pilot.pause()
        assert pages == ["context/refunds"]


def test_a_run_opening_read_from_history_says_so_too() -> None:
    from mycelium.tui.data import reads
    from mycelium_backend_client.models import MessageRead

    def read(event: str) -> Said:
        message = MessageRead.from_dict(
            {
                "id": "00000000-0000-0000-0000-000000000001",
                "sender_handle": "conductor",
                "message_type": "broadcast",
                "content": "Review of #12",
                "created_at": T0.isoformat(),
                "metadata": {"conductor": {"event": event}},
            }
        )
        return reads.said(message, ROOM)

    assert read("open").opens_run
    assert not read("step").opens_run
