# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The snapshot tests' recording: one moment of the hub, kept in pieces with
each answer once, and replayed as a room's opening with a scene's reads on top."""

from __future__ import annotations

import itertools
from pathlib import Path

import httpx

from mycelium.tui.shots.recorded import Recorder, Replay, beyond, read_id, save
from mycelium.tui.state.model import RoomName

ROOM = RoomName("acme")


def ticking() -> httpx.MockTransport:
    """A hub that dates each answer from when it's asked, as the mock does."""
    clock = itertools.count()
    return httpx.MockTransport(lambda _r: httpx.Response(200, json={"at": next(clock)}))


def test_a_read_is_asked_once_in_a_recording_and_kept_by_each_scene() -> None:
    heard: dict = {}
    first, second = Recorder(heard), Recorder(heard)
    first.inner = second.inner = ticking()
    for recorder in (first, second):
        with httpx.Client(transport=recorder, base_url="http://hub") as client:
            client.get("/api/board")
    assert first.kept == second.kept == {"GET /api/board": {"status": 200, "body": {"at": 0}}}


def test_a_scene_keeps_only_what_its_room_didnt_read_or_read_differently() -> None:
    opening = {"GET /a": {"status": 200, "body": 1}, "GET /b": {"status": 200, "body": 2}}
    scene = {
        **opening,
        "GET /b": {"status": 200, "body": 3},
        "GET /c": {"status": 404, "body": None},
    }
    assert beyond(scene, opening) == {
        "GET /b": {"status": 200, "body": 3},
        "GET /c": {"status": 404, "body": None},
    }


def test_each_answer_is_kept_once_and_whats_gone_is_removed(tmp_path: Path) -> None:
    shared = {"status": 200, "body": {"runners": []}}
    save(
        tmp_path,
        {ROOM: {"GET /a": {"status": 200, "body": 1}}},
        {"one": {"GET /r": shared}, "two": {"GET /r": shared}},
    )
    assert [p.stem for p in (tmp_path / "reads").glob("*.json")] == [read_id(shared)]

    save(tmp_path, {ROOM: {}}, {"one": {}})
    assert not (tmp_path / "scenes" / "two.json").exists()
    assert list((tmp_path / "reads").glob("*.json")) == []


def test_a_scene_is_replayed_on_its_rooms_opening(tmp_path: Path) -> None:
    save(
        tmp_path,
        {
            ROOM: {
                "GET /api/a": {"status": 200, "body": 1},
                "GET /api/b": {"status": 200, "body": 2},
            }
        },
        {"scene": {"GET /api/b": {"status": 200, "body": 3}}},
    )
    with httpx.Client(
        transport=Replay.for_scene(tmp_path, ROOM, "scene"), base_url="http://x"
    ) as c:
        assert c.get("/api/a").json() == 1
        assert c.get("/api/b").json() == 3
        assert c.get("/api/c").status_code == 404  # noqa: PLR2004
    with httpx.Client(transport=Replay.for_scene(tmp_path, ROOM), base_url="http://x") as c:
        assert c.get("/api/b").json() == 2
