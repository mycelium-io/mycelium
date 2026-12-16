# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``room watch`` and the hub's "is working" frames.

The hub raises an ``agent_activity`` frame on the live stream when an agent
starts and finishes a turn. ``room watch`` leaves it out unless asked with
``--activity``, so the terminal view and ``--json`` read as they did before;
asked, it says who is working and in which task.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from mycelium.commands import room as room_cmd
from tests.conftest import install_stand_in_hub

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig

ROOM = "atlas"
LIVE = f"urn:mycelium:episode:{ROOM}:live"
THREAD = "urn:mycelium:episode:atlas:t3aa11bb"


def _config() -> MyceliumConfig:
    return cast("MyceliumConfig", SimpleNamespace(server=SimpleNamespace(api_url="http://hub")))


def _activity(state: str, episode: str | None = THREAD, handle: str = "design") -> dict:
    """An ``agent_activity`` frame as ``app.services.activity.signal`` sends it."""
    return {
        "type": "agent_activity",
        "message_type": "agent_activity",
        "room_name": ROOM,
        "sender_handle": handle,
        "handle": handle,
        "state": state,
        "episode": episode,
        "ttl_s": 90,
        "created_at": "2026-12-08T10:00:00+00:00",
    }


def _chat(text: str) -> dict:
    """A message said in the room itself, as the live stream carries it."""
    envelope = {
        "content": text,
        "envelope": {
            "header": {"kind": "exchange", "message": {"episode": LIVE, "parents": []}},
            "payload": {"type": "message"},
        },
    }
    return {
        "message_type": "envelope_exchange",
        "sender_handle": "julia",
        "content": json.dumps(envelope),
        "episode": LIVE,
    }


FRAMES = [_activity("responding"), _chat("standup in five"), _activity("done")]


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the watch loop over ``FRAMES`` and hand back what it printed."""

    class _Stream:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        @staticmethod
        def iter_lines():
            for frame in FRAMES:
                yield f"data: {json.dumps(frame)}"

    class _Client:
        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def stream(self, _method, _path):
            return _Stream()

    monkeypatch.setattr(room_cmd, "hub_client", lambda *_a, **_k: _Client())
    monkeypatch.setattr(room_cmd, "_agent_owner_map", lambda _r: {})
    hub = install_stand_in_hub(monkeypatch)
    hub.answer = lambda request: (
        {"participants": [], "total": 0}
        if request.url.path.endswith("/sessions")
        else {"messages": [], "total": 0}
    )
    asked: list[str] = []

    def thread_tasks(_config, room):
        asked.append(room)
        return {THREAD: ("work/pin-strcase-utils", "Pin strcase-utils to 4.1.2")}

    monkeypatch.setattr("mycelium.chat.thread_tasks", thread_tasks)

    def run(**options) -> tuple[str, list[str]]:
        room_cmd._watch_room(_config(), ROOM, 0, **options)
        return capsys.readouterr().out, asked

    return run


def test_without_activity_the_view_is_unchanged(watch) -> None:
    out, asked = watch()
    assert "standup in five" in out
    assert "working" not in out
    assert "design" not in out
    assert asked == [], "the board is read only for --activity"


def test_without_activity_json_prints_only_what_the_view_shows(watch) -> None:
    out, _ = watch(as_json=True)
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line["message_type"] for line in lines] == ["envelope_exchange"]
    # No header, no replay: one frame per line, as the hub sent it.
    assert lines[0]["sender_handle"] == "julia"


def test_activity_says_who_is_working_and_in_which_task(watch) -> None:
    out, _ = watch(activity=True)
    assert "@design is working in Pin strcase-utils to 4.1.2" in out
    assert "@design is done" in out
    assert out.index("is working") < out.index("standup in five") < out.index("is done")


def test_activity_as_json_is_the_hub_s_frame_and_its_task(watch) -> None:
    out, asked = watch(as_json=True, activity=True)
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line["message_type"] for line in lines] == [
        "agent_activity",
        "envelope_exchange",
        "agent_activity",
    ]
    working, done = lines[0], lines[2]
    assert working["state"] == "responding"
    assert done["state"] == "done"
    for frame in (working, done):
        assert frame["handle"] == "design"
        assert frame["episode"] == THREAD
        assert frame["ttl_s"] == 90
        assert frame["created_at"] == "2026-12-08T10:00:00+00:00"
        assert frame["task"] == {"key": "work/pin-strcase-utils", "title": "Pin strcase-utils to 4.1.2"}
    assert asked == [ROOM], "the board is read once, not once per frame"


def test_activity_in_the_room_itself_names_no_task(watch, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "tests.test_watch_activity.FRAMES", [_activity("responding", LIVE), _activity("done", None)]
    )
    out, asked = watch(as_json=True, activity=True)
    lines = [json.loads(line) for line in out.splitlines()]
    assert [line["task"] for line in lines] == [None, None]
    assert asked == []


def test_stopping_with_ctrl_c_leaves_the_json_stream_clean(monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    def interrupted(*_a, **_k):
        print(json.dumps({"message_type": "envelope_exchange"}))  # noqa: T201
        raise KeyboardInterrupt

    monkeypatch.setattr(room_cmd, "_watch_room", interrupted)
    monkeypatch.setattr(room_cmd.MyceliumConfig, "load", staticmethod(_config))
    result = CliRunner().invoke(room_cmd.app, ["watch", ROOM, "--json"])
    assert result.exit_code == 0
    assert [json.loads(line) for line in result.stdout.splitlines() if line.strip()] == [
        {"message_type": "envelope_exchange"}
    ]
    assert "[Stopped]" in result.stderr
