# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``room watch`` shows each kind of event as the room's ``chat-events`` says,
and ``--events <file>`` lets one watcher choose for itself.

The file has the setting's shape (TOML or JSON), is checked before anything
connects, wins over the room for the kinds it names, and leaves the room's
setting alone. The kinds table is held to ``contracts/chat-events.json``.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest
from typer.testing import CliRunner

from mycelium import chat_events
from mycelium.commands import room as room_cmd
from tests.conftest import install_stand_in_hub

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig

ROOM = "cafe"
LIVE = f"urn:mycelium:episode:{ROOM}:live"
THREAD = f"urn:mycelium:episode:{ROOM}:t1aa"
CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "chat-events.json").read_text()
)
KINDS = [k for g in CONTRACT["groups"] for k in g["kinds"]]


def _config() -> MyceliumConfig:
    return cast("MyceliumConfig", SimpleNamespace(server=SimpleNamespace(api_url="http://hub")))


def _exchange(payload: dict, *, sender: str = "system", content: str = "") -> dict:
    envelope = {
        "header": {"kind": "exchange", "message": {"episode": LIVE, "parents": []}},
        "payload": payload,
    }
    return {
        "message_type": "envelope_exchange",
        "sender_handle": sender,
        "content": json.dumps({"content": content, "envelope": envelope}),
        "episode": LIVE,
    }


def _ping() -> dict:
    return _exchange(
        {"type": "ping", "data": {"episode": THREAD, "sender": "design", "message": "m1"}}
    )


def _notice(subkind: str, **data: Any) -> dict:
    return _exchange(
        {
            "type": "notice",
            "data": {
                "subkind": subkind,
                "key": "work/winter-timetable",
                "title": "Publish the winter timetable",
                **data,
            },
        }
    )


def _saved(key: str, *, base_version: int | None) -> dict:
    data = {"key": key, "base_version": base_version, "updated_by": "julia"}
    envelope = {"header": {"kind": "knowledge"}, "payload": {"data": data}}
    return {
        "message_type": "envelope_knowledge",
        "sender_handle": "system",
        "content": json.dumps({"content": f"{key} saved", "envelope": envelope}),
    }


def _said(text: str) -> dict:
    return _exchange({"type": "message"}, sender="julia", content=text)


@pytest.fixture
def watch(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    """Run the watch over ``frames`` in a room whose setting is ``room``, and
    hand back what it printed and what it asked the hub."""
    asked: list[str] = []

    def run(frames: list[dict], room: dict[str, str] | None = None, **options: Any) -> str:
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

        def answer(request):
            asked.append(request.url.path)
            if request.url.path.endswith("/settings"):
                if room is None:
                    return []
                return [
                    {
                        "id": "chat-events",
                        "kind": "events",
                        "value": room,
                        "source": "room",
                        "hub_value": {},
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

    run.asked = asked  # ty: ignore[unresolved-attribute]
    return run


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


# ── the kinds are the contract's ─────────────────────────────────────────────


def test_every_kind_takes_the_contracts_values_and_default() -> None:
    assert list(chat_events.KINDS) == [k["id"] for k in KINDS]
    for kind in KINDS:
        assert set(chat_events.KINDS[kind["id"]]) == set(kind["values"])
        assert chat_events.DEFAULTS[kind["id"]] == kind["default"]
    assert tuple(CONTRACT["not_in_chat"]["memory_prefixes"]) == chat_events.MEMORY_NOT_IN_CHAT


def _frame_for(source: dict) -> dict:
    """A wire frame of the event a kind's ``from`` names."""
    ((what, value),) = source.items()
    if what == "notice":
        return _notice(value)
    if what == "upstream":
        return _notice("upstream", change=value)
    if what == "ping":
        return _ping()
    if what == "memory":
        key = {
            "created": "context/menu",
            "updated": "context/menu",
            "setting": "settings/x",
            "upload": "uploads/a.png",
        }[value]
        return _saved(key, base_version=None if value in ("created", "setting", "upload") else 2)
    if what == "frame":
        return {
            "message_type": value,
            "sender_handle": "design",
            "content": json.dumps({"handle": "design"}),
        }
    if what == "run":
        return _exchange(
            {"type": "message", "data": {"conductor": {"event": "open"}}}, content="opening"
        )
    return {"message_type": "coordination_consensus", "content": "{}"}


@pytest.mark.parametrize("kind", KINDS, ids=lambda k: k["id"])
def test_each_kind_is_what_its_wire_event_is_read_as(kind: dict) -> None:
    frame = _frame_for(kind["from"])
    data = json.loads(frame["content"]) if isinstance(frame.get("content"), str) else frame
    assert chat_events.kind_of(frame, data) == kind["id"]


def test_what_was_said_is_no_kind_and_a_board_rows_save_never_shows() -> None:
    said = _said("hello")
    assert chat_events.kind_of(said, json.loads(said["content"])) is None
    row = _saved("work/winter-timetable", base_version=None)
    assert chat_events.kind_of(row, json.loads(row["content"])) == chat_events.NONE


# ── the file ─────────────────────────────────────────────────────────────────


def test_toml_and_json_read_the_same(tmp_path: Path) -> None:
    toml = _write(tmp_path, "w.toml", 'thread-message = "off"\nmemory-created = "on"\n')
    data = _write(tmp_path, "w.json", '{"thread-message": "off", "memory-created": "on"}')
    want = {"thread-message": "off", "memory-created": "on"}
    assert chat_events.read_file(toml) == chat_events.read_file(data) == want


@pytest.mark.parametrize(
    ("name", "text", "says"),
    [
        ("w.toml", 'thread-messages = "off"\n', "'thread-messages' isn't a kind"),
        ("w.toml", 'thread-message = "on"\n', "thread-message takes each or latest or off"),
        ("w.json", '{"filed": true}', "filed takes on or off, not true"),
        ("w.json", '["filed"]', "should map each kind"),
        ("w.toml", "thread-message = \n", "isn't valid TOML"),
        ("w.yaml", "filed: on\n", "is .toml or .json"),
    ],
)
def test_a_file_that_cant_be_used_says_why(tmp_path: Path, name: str, text: str, says: str) -> None:
    with pytest.raises(chat_events.EventsFileError, match=None) as err:
        chat_events.read_file(_write(tmp_path, name, text))
    assert says in str(err.value)


def test_a_bad_file_stops_the_watch_before_it_connects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mycelium.cli import app

    hub = install_stand_in_hub(monkeypatch)
    path = _write(tmp_path, "w.toml", 'nope = "on"\n')
    result = CliRunner().invoke(app, ["room", "watch", ROOM, "--events", str(path)])
    assert result.exit_code == 2
    assert "'nope' isn't a kind" in result.output
    assert hub.requests == []


# ── the watch ────────────────────────────────────────────────────────────────


def test_the_room_s_choice_shows_a_new_task_and_hides_a_new_version(watch) -> None:
    out = watch([_notice("filed"), _saved("context/menu", base_version=3), _said("hello")])
    assert "Publish the winter timetable" in out
    assert "context/menu saved" not in out
    assert "hello" in out


def test_a_file_turning_thread_messages_off_leaves_what_was_said(watch, tmp_path: Path) -> None:
    own = chat_events.read_file(_write(tmp_path, "w.toml", 'thread-message = "off"\n'))
    out = watch([_ping(), _said("standup in five")], room={"thread-message": "each"}, own=own)
    assert "activity in" not in out
    assert "standup in five" in out


def test_a_file_turning_new_versions_on_shows_them(watch, tmp_path: Path) -> None:
    own = chat_events.read_file(_write(tmp_path, "w.json", '{"memory-updated": "on"}'))
    assert "context/menu saved" in watch([_saved("context/menu", base_version=3)], own=own)


def test_a_kind_the_file_doesnt_name_follows_the_room(watch, tmp_path: Path) -> None:
    own = chat_events.read_file(_write(tmp_path, "w.toml", 'thread-message = "off"\n'))
    out = watch(
        [_notice("filed"), _notice("claimed"), _ping()],
        room={"filed": "off", "claimed": "on"},
        own=own,
    )
    # The room's: filed off, claimed on. The file's: no thread lines.
    assert out.count("Publish the winter timetable") == 1
    assert "activity in" not in out


def test_all_turns_every_kind_on_and_the_file_still_turns_one_off(watch, tmp_path: Path) -> None:
    frames = [_notice("claimed"), _saved("context/menu", base_version=3), _notice("expired")]
    out = watch(frames, room={"claimed": "off"}, everything=True)
    assert "context/menu saved" in out
    own = chat_events.read_file(_write(tmp_path, "w.toml", 'memory-updated = "off"\n'))
    out = watch(frames, room={"claimed": "off"}, everything=True, own=own)
    assert "context/menu saved" not in out


def test_all_still_follows_what_the_chat_never_shows(watch, tmp_path: Path) -> None:
    """A refresh frame and a board row's save have no kind a file could name:
    a plain watch leaves them out, and --all follows them, file or not."""
    changed = {
        "message_type": "memory_changed",
        "key": "context/menu",
        "version": 4,
        "updated_by": "julia",
    }
    frames = [changed, _saved("work/winter-timetable", base_version=2)]
    plain = watch(frames)
    assert "context/menu" not in plain
    assert "work/winter-timetable saved" not in plain
    own = chat_events.read_file(_write(tmp_path, "w.toml", 'memory-updated = "off"\n'))
    for options in ({"everything": True}, {"everything": True, "own": own}):
        out = watch(frames, **options)
        assert "context/menu" in out
        assert "work/winter-timetable saved" in out


def test_json_prints_only_the_frames_the_choice_shows(watch, tmp_path: Path) -> None:
    own = chat_events.read_file(
        _write(tmp_path, "w.toml", 'thread-message = "off"\nfiled = "off"\n')
    )
    printed = watch([_ping(), _notice("filed"), _said("hello")], own=own, as_json=True)
    frames = [json.loads(line) for line in printed.splitlines()]
    assert [json.loads(f["content"])["content"] for f in frames] == ["hello"]


def test_the_rooms_own_setting_is_never_written(watch, tmp_path: Path) -> None:
    own = chat_events.read_file(_write(tmp_path, "w.toml", 'thread-message = "off"\n'))
    watch([_ping()], own=own)
    assert all("/memory" not in path for path in watch.asked)


def test_the_contracts_example_file_reads_the_same_as_toml_and_json(tmp_path: Path) -> None:
    example = CONTRACT["watcher_file"]
    toml = chat_events.read_file(_write(tmp_path, "w.toml", example["toml"]))
    data = chat_events.read_file(_write(tmp_path, "w.json", json.dumps(example["json"])))
    assert toml == data == example["json"]
