# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``room watch`` follows the ``thread-message`` kind of the room's ``chat-events``.

The hub never sends a thread's text in the room; a thread write raises a ping,
and the watch prints a line for it. The room's setting says how many: a line
for each, one per run from a thread, or none.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

from mycelium.commands import room as room_cmd
from tests.conftest import install_stand_in_hub

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig

ROOM = "dependencies"
LIVE = f"urn:mycelium:episode:{ROOM}:live"
PIN = f"urn:mycelium:episode:{ROOM}:t1aa"
COOLDOWN = f"urn:mycelium:episode:{ROOM}:t2bb"
CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "chat-events.json"


def _config() -> MyceliumConfig:
    return cast("MyceliumConfig", SimpleNamespace(server=SimpleNamespace(api_url="http://hub")))


def _frame(payload: dict, episode: str = LIVE, sender: str = "system", content: str = "") -> dict:
    envelope = {
        "header": {"kind": "exchange", "message": {"episode": episode, "parents": []}},
        "payload": payload,
    }
    return {
        "message_type": "envelope_exchange",
        "sender_handle": sender,
        "content": json.dumps({"content": content, "envelope": envelope}),
        "episode": episode,
    }


def _ping(thread: str, sender: str, message: str) -> dict:
    return _frame(
        {"type": "ping", "data": {"episode": thread, "sender": sender, "message": message}}
    )


def _said(text: str) -> dict:
    return _frame({"type": "message"}, sender="julia", content=text)


def _setting_written() -> dict:
    """The record a write to the room's setting leaves on the stream."""
    data = {"key": "settings/chat-events", "updated_by": "julia"}
    envelope = {"header": {"kind": "knowledge"}, "payload": {"data": data}}
    return {
        "message_type": "envelope_knowledge",
        "sender_handle": "system",
        "content": json.dumps({"content": "memory updated", "envelope": envelope}),
    }


# Two messages in the strcase-utils pin thread, one in the room, one in the cooldown's.
FRAMES = [
    _ping(PIN, "design", "m1"),
    _ping(PIN, "builder", "m2"),
    _said("standup in five"),
    _ping(PIN, "design", "m3"),
    _ping(COOLDOWN, "design", "m4"),
]


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the watch loop over ``frames`` in a room set to ``setting`` (each
    value read from the hub in turn), and hand back what it printed."""

    def run(setting: list[str | None], frames: list[dict] = FRAMES, **options) -> str:
        class _Stream:
            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

            @staticmethod
            def iter_lines():
                for frame in frames:
                    yield f"data: {json.dumps(frame)}"

        class _Client:
            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

            def stream(self, _method, _path):
                return _Stream()

        answers = iter(setting)

        def answer(request):
            if request.url.path.endswith("/settings"):
                value = next(answers)
                if value is None:
                    return []
                return [
                    {
                        "id": "chat-events",
                        "kind": "events",
                        "value": {"filed": "on", "thread-message": value},
                        "source": "room",
                        "hub_value": {"filed": "on", "thread-message": "each"},
                    }
                ]
            if request.url.path.endswith("/sessions"):
                return {"participants": [], "total": 0}
            return {"messages": [], "total": 0}

        monkeypatch.setattr(room_cmd, "hub_client", lambda *_a, **_k: _Client())
        monkeypatch.setattr(room_cmd, "_agent_owner_map", lambda _r: {})
        install_stand_in_hub(monkeypatch).answer = answer
        room_cmd._watch_room(_config(), ROOM, 0, **options)
        return capsys.readouterr().out

    return run


def _ping_lines(out: str) -> list[str]:
    return [line.strip() for line in out.splitlines() if "activity in" in line]


def test_each_prints_a_line_for_every_thread_message(watch) -> None:
    lines = _ping_lines(watch(["each"]))
    assert len(lines) == 4
    assert "t1aa" in lines[0]
    assert "@builder" in lines[1]
    assert "t2bb" in lines[3]


def test_the_default_is_each(watch) -> None:
    assert len(_ping_lines(watch([None]))) == 4


def test_latest_prints_one_line_per_run_from_a_thread(watch) -> None:
    lines = _ping_lines(watch(["latest"]))
    # The first two are one run; the room's message ends it, so the third
    # strcase-utils pin message starts another; the cooldown's is its own.
    assert [("t1aa" in line, "t2bb" in line) for line in lines] == [
        (True, False),
        (True, False),
        (False, True),
    ]


def test_off_prints_no_thread_lines_and_keeps_what_the_room_said(watch) -> None:
    out = watch(["off"])
    assert _ping_lines(out) == []
    assert "standup in five" in out


def test_the_watch_follows_a_change_to_the_setting(watch) -> None:
    frames = [_ping(PIN, "design", "m1"), _setting_written(), _ping(COOLDOWN, "design", "m2")]
    lines = _ping_lines(watch(["each", "off"], frames=frames))
    assert len(lines) == 1
    assert "t1aa" in lines[0]


@pytest.mark.parametrize(("setting", "count"), [("each", 4), ("latest", 3), ("off", 0)])
def test_json_follows_the_setting_too(watch, setting, count) -> None:
    frames = [json.loads(line) for line in watch([setting], as_json=True).splitlines()]
    pings = [f for f in frames if '"ping"' in f["content"]]
    assert len(pings) == count
    assert len(frames) == count + 1, "the room's own message is printed whatever the setting"


def test_the_choices_are_the_contract_s() -> None:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    assert contract["setting"] == room_cmd.CHAT_EVENTS_SETTING
    kinds = [k for g in contract["groups"] for k in g["kinds"]]
    row = next(k for k in kinds if k["id"] == room_cmd.THREAD_MESSAGES_KIND)
    assert tuple(row["values"]) == room_cmd.THREAD_MESSAGES_CHOICES
    assert row["default"] == room_cmd.THREAD_MESSAGES_DEFAULT
