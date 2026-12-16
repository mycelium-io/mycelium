# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Ticking a check and filing a follow-up: each written at the version the
reader read, through the fields route, keeping everything else the memory
says; and a follow-up never filed twice."""

from __future__ import annotations

import json
from typing import Any

import httpx

from mycelium.tui.data.blocks import interactive as kept
from mycelium.tui.data.commands import Commands
from mycelium.tui.shots import camera
from mycelium.tui.state import events as ev
from mycelium.tui.state.blocks.interactive import FollowUp, interactive
from mycelium.tui.state.model import Handle
from tests.tui.blocks.helpers import ACTIONS, CHECK, FILED, FOLLOW_UP, TICKED
from tests.tui.conftest import ROOM, T0

KEY = "reviews/detour-notice"
#: Another block's entry, with a field this TUI doesn't know, kept as it is.
OTHER = {"source": "type: check\nfor: ana\ntext: Something else", "note": "kept"}


class Hub:
    """The memory at ``version`` with ``meta``, and what was written."""

    def __init__(self, version: int = 4, meta: dict[str, Any] | None = None) -> None:
        self.version = version
        self.meta = meta if meta is not None else {"mycelium-render": [], kept.KEY: [OTHER]}
        self.fields: list[dict[str, Any]] = []
        self.tasks: list[dict[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        at = T0.isoformat()
        if request.method == "GET" and path == f"/api/rooms/{ROOM}/memory/{KEY}":
            return httpx.Response(200, json=self._memory(KEY, self.version, self.meta))
        if request.method == "POST" and path == f"/api/rooms/{ROOM}/fields":
            body = json.loads(request.content)
            self.fields.append(body)
            return httpx.Response(200, json={"key": KEY, "fields": {}, "version": self.version + 1})
        if request.method == "POST" and path == f"/api/rooms/{ROOM}/tasks":
            body = json.loads(request.content)
            self.tasks.append(body)
            return httpx.Response(
                201, json=self._memory("work/show-the-detour", 1, {}) | {"created_at": at}
            )
        return httpx.Response(404, json={"detail": path})

    def _memory(self, key: str, version: int, meta: dict[str, Any]) -> dict[str, Any]:
        at = T0.isoformat()
        return {
            "id": "00000000-0000-0000-0000-000000000001",
            "room_name": ROOM,
            "key": key,
            "value": "the review",
            "created_by": "builder",
            "version": version,
            "created_at": at,
            "updated_at": at,
            "meta": meta,
        }


def commands(hub: Hub) -> Commands:
    return Commands(
        camera.client("http://hub", httpx.MockTransport(hub)), Handle("julia"), here=lambda: None
    )


def test_a_tick_writes_one_key_at_the_version_read_keeping_every_other_entry() -> None:
    hub = Hub()
    assert commands(hub).tick(ROOM, KEY, read=4, source=CHECK, ticked=True) is None
    (written,) = hub.fields
    assert written["key"] == KEY
    assert written["handle"] == "julia"
    assert written["base_version"] == 4
    # Only the blocks' key is written; the fields route keeps the rest.
    assert list(written["fields"]) == [kept.KEY]
    other, mine = written["fields"][kept.KEY]
    assert other == OTHER
    assert mine["source"] == CHECK
    assert set(mine["checked"]) == set(ACTIONS["state_fields"]["checked"])
    assert mine["checked"]["by"] == "julia"
    # The version the reader saw, since that's what they confirmed, not
    # the one the tick is saved as.
    assert mine["checked"]["version"] == written["base_version"] == 4


def test_an_untick_takes_the_tick_off_and_keeps_the_rest() -> None:
    noted = {**TICKED, "note": "kept"}
    hub = Hub(meta={kept.KEY: [noted, OTHER]})
    assert commands(hub).tick(ROOM, KEY, read=4, source=CHECK, ticked=False) is None
    assert hub.fields[0]["fields"][kept.KEY] == [{"source": CHECK, "note": "kept"}, OTHER]


def test_an_untick_drops_an_entry_left_saying_nothing() -> None:
    hub = Hub(meta={kept.KEY: [TICKED, OTHER]})
    assert commands(hub).tick(ROOM, KEY, read=4, source=CHECK, ticked=False) is None
    assert hub.fields[0]["fields"][kept.KEY] == [OTHER]


def test_a_memory_that_moved_since_it_was_read_is_not_ticked() -> None:
    hub = Hub(version=5)
    said = commands(hub).tick(ROOM, KEY, read=4, source=CHECK, ticked=True)
    assert isinstance(said, ev.Problem)
    assert "changed since you read it" in said.reason
    assert hub.fields == []


def test_a_follow_up_is_filed_for_its_reader_and_recorded_on_its_block() -> None:
    hub = Hub()
    follow = interactive(FOLLOW_UP)
    assert isinstance(follow, FollowUp)
    filed = commands(hub).file_follow_up(ROOM, KEY, read=4, follow_up=follow)
    assert filed == "work/show-the-detour"
    (task,) = hub.tasks
    assert task["title"] == "Show the detour on the departures board"
    assert task["assignee"] == "design"
    (written,) = hub.fields
    assert written["base_version"] == 4
    mine = written["fields"][kept.KEY][-1]
    assert set(mine) == set(FILED)
    assert mine["source"] == FOLLOW_UP
    assert set(mine["filed"]) == set(ACTIONS["state_fields"]["filed"])
    assert mine["filed"]["key"] == "work/show-the-detour"


def test_a_follow_up_filed_meanwhile_is_not_filed_again() -> None:
    hub = Hub(meta={kept.KEY: [{**FILED, "filed": {**FILED["filed"], "key": "work/theirs"}}]})
    follow = interactive(FOLLOW_UP)
    assert isinstance(follow, FollowUp)
    said = commands(hub).file_follow_up(ROOM, KEY, read=4, follow_up=follow)
    assert isinstance(said, ev.Problem)
    assert "work/theirs" in said.reason
    assert hub.tasks == []
    assert hub.fields == []


def test_a_refused_write_is_said() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(409, json={"detail": "moved"})
        return Hub()(request)

    commands_ = Commands(
        camera.client("http://hub", httpx.MockTransport(refuse)), Handle("julia"), here=lambda: None
    )
    said = commands_.tick(ROOM, KEY, read=4, source=CHECK, ticked=True)
    assert isinstance(said, ev.Problem)
    assert said.reason.startswith("Couldn't tick it")


def test_a_filed_task_whose_record_is_refused_is_named_so_it_isnt_filed_twice() -> None:
    hub = Hub()

    def moved_meanwhile(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/fields"):
            return httpx.Response(409, json={"detail": "changed since version 4"})
        return hub(request)

    follow = interactive(FOLLOW_UP)
    assert isinstance(follow, FollowUp)
    commands_ = Commands(
        camera.client("http://hub", httpx.MockTransport(moved_meanwhile)),
        Handle("julia"),
        here=lambda: None,
    )
    said = commands_.file_follow_up(ROOM, KEY, read=4, follow_up=follow)
    assert isinstance(said, ev.Problem)
    assert said.reason.startswith("Filed as work/show-the-detour, but the page changed,")
    assert "isn't marked filed yet" in said.reason
    assert len(hub.tasks) == 1
