# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Frames off the wire, as the hub sends them (``persister.bus_frame``)."""

from __future__ import annotations

import json
from typing import Any

from mycelium.tui.data import frames
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import Handle, MessageId, Notice, Ping, Raised, Said
from tests.tui.conftest import T0

ROOM = "acme"
LIVE = "urn:mycelium:episode:acme:live"
THREAD = "urn:mycelium:episode:acme:t1"


def exchange(payload: dict[str, Any], *, subkind: str | None = None, **more: Any) -> dict[str, Any]:
    header: dict[str, Any] = {
        "kind": "exchange",
        "message": {"id": "w1", "parents": ["w0"], "episode": more.pop("episode", LIVE)},
    }
    if subkind:
        header["subkind"] = subkind
    content = {"envelope": {"header": header, "payload": payload}, **more.pop("content", {})}
    return {
        "id": "w1",
        "read_id": "r1",
        "sender_handle": "ana",
        "message_type": "envelope_exchange",
        "content": json.dumps(content),
        "created_at": T0.isoformat(),
        "episode": header["message"]["episode"],
    }


def test_a_message_in_the_room_has_no_thread_and_keeps_both_ids() -> None:
    got = frames.frame(exchange({"type": "message"}, content={"content": "hello"}), ROOM, T0)
    assert isinstance(got, Said)
    assert (got.id, got.wire_id, got.episode, got.text) == ("r1", "w1", None, "hello")


def test_a_message_in_a_thread_keeps_the_hubs_episode() -> None:
    frame = exchange({"type": "message"}, episode=THREAD, content={"content": "x"})
    got = frames.frame(frame, ROOM, T0)
    assert isinstance(got, Said) and got.episode == THREAD


def test_a_context_block_leaves_the_text_for_the_chip() -> None:
    text = "look\n\n```mycelium-context\nref: geumul:scene/kitchen\n```"
    got = frames.frame(exchange({"type": "message"}, content={"content": text}), ROOM, T0)
    assert isinstance(got, Said)
    assert got.text == "look" and got.context is not None and got.context.label == "kitchen"


def test_a_ping_and_a_notice() -> None:
    p = frames.frame(
        exchange({"type": "ping", "data": {"episode": THREAD, "sender": "bo", "message": "m"}}),
        ROOM,
        T0,
    )
    assert isinstance(p, Ping) and (p.episode, p.sender, p.message) == (THREAD, "bo", "m")
    data = {"subkind": "filed", "key": "work/x", "title": "X", "kind": "decision", "for": "@cy"}
    n = frames.frame(exchange({"type": "notice", "data": data}), ROOM, T0)
    assert isinstance(n, Notice) and (n.kind, n.for_) == ("decision", "cy")


def test_a_reaction_and_an_edit_are_events_not_rows() -> None:
    reaction = {"emoji": "👍", "message": "r0", "on": False}
    got = frames.frame(
        exchange({"type": "message"}, subkind="reaction", content={"reaction": reaction}), ROOM, T0
    )
    assert got == ev.Reacted(MessageId("r0"), "w0", "👍", Handle("ana"), on=False)
    edit = frames.frame(
        exchange({"type": "message"}, subkind="amend", content={"content": "new"}), ROOM, T0
    )
    assert edit == ev.Amended("w0", Handle("ana"), "new")
    # The hub names the revised message's read id beside its wire id.
    raw = exchange({"type": "message"}, subkind="amend", content={"content": "new"})
    edit = frames.frame({**raw, "amends_read_id": "r0"}, ROOM, T0)
    assert edit == ev.Amended("w0", Handle("ana"), "new", "r0")


def test_coordination_and_activity() -> None:
    joined = {
        "message_type": "coordination_join",
        "sender_handle": "bo",
        "created_at": T0.isoformat(),
        "id": "j",
        "content": json.dumps({"handle": "bo", "intent": "on it"}),
    }
    got = frames.frame(joined, ROOM, T0)
    assert isinstance(got, Raised) and got.text == "bo joined: on it"
    working = frames.frame(
        {"type": "agent_activity", "handle": "@Bo", "state": "responding", "ttl_s": 30}, ROOM, T0
    )
    assert isinstance(working, ev.Working) and working.activity.handle == "bo"
    assert (working.activity.until - T0).seconds == 30
    assert frames.frame(
        {"type": "agent_activity", "handle": "bo", "state": "done"}, ROOM, T0
    ) == ev.Done(Handle("bo"))


def test_what_isnt_drawn_is_none() -> None:
    tick = {"message_type": "coordination_tick", "created_at": T0.isoformat(), "content": "{}"}
    assert frames.frame(tick, ROOM, T0) is None
    assert (
        frames.frame(
            {
                "message_type": "envelope_exchange",
                "created_at": T0.isoformat(),
                "content": "not json",
            },
            ROOM,
            T0,
        )
        is None
    )


def test_a_frame_with_no_text_is_not_a_message() -> None:
    # A negotiation's tick carries its envelope's fields and no text: the app
    # draws nothing for it, and neither does the TUI.
    frame = {
        "sender_handle": "conductor",
        "message_type": "envelope_exchange",
        "created_at": T0.isoformat(),
        "content": {
            "header": {"protocol": "ioc", "kind": "exchange", "subkind": "tick"},
            "payload": {"type": "propose", "data": {"offer": {"launch": "thursday"}}},
        },
    }
    assert frames.frame(frame, ROOM, T0) is None
