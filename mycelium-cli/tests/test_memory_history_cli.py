# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``memory history``, ``get --version``, ``get --body``, ``restore`` and who ``rm`` names.

Node-free: the hub is a stand-in at httpx's transport.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from mycelium.cli import app
from tests.conftest import StandInHub, install_stand_in_hub, memory_read

runner = CliRunner()

PLAN = "# Plan\n\n## Goals\n\n- [[context/notes]] stays as written\n- 50% done"


@pytest.fixture(autouse=True)
def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MYCELIUM_ROOM_ID", "demo")
    monkeypatch.setenv("MYCELIUM_AGENT_HANDLE", "alice")
    monkeypatch.setenv("COLUMNS", "200")


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> StandInHub:
    return install_stand_in_hub(monkeypatch)


def _version(version: int, state: str, **over: Any) -> dict[str, Any]:
    return {
        "version": version,
        "by": "alice",
        "at": "2026-11-30T10:00:00+00:00",
        "state": state,
        "ended_by": None,
        "ended_at": None,
        "bytes": 2048,
        "lines": 40,
        **over,
    }


def test_history_lists_each_version_with_who_when_and_size(hub: StandInHub) -> None:
    hub.answer = lambda _r: {
        "key": "context/plan",
        "current_version": 2,
        "versions": [
            _version(1, "replaced", ended_by="bob", ended_at="2026-11-30T11:00:00+00:00"),
            _version(2, "current", by="bob", bytes=300, lines=1),
        ],
    }
    result = runner.invoke(app, ["memory", "history", "context/plan"])
    assert result.exit_code == 0, result.output
    [sent] = hub.sent("GET", "/api/rooms/demo/memory-history")
    assert sent.url.params["key"] == "context/plan"
    assert "v1" in result.output
    assert "replaced by bob 2026-11-30 11:00" in result.output
    assert "2.0 KB, 40 lines" in result.output
    assert "300 B, 1 line" in result.output
    assert "current" in result.output


def test_history_shows_a_state_it_does_not_know_as_sent(hub: StandInHub) -> None:
    hub.answer = lambda _r: {
        "key": "k",
        "current_version": None,
        "versions": [_version(1, "archived", ended_by="bob")],
    }
    result = runner.invoke(app, ["memory", "history", "k"])
    assert result.exit_code == 0, result.output
    assert "archived by bob" in result.output


def test_history_of_an_unknown_key_says_so(hub: StandInHub) -> None:
    hub.answer = lambda _r: (404, {"detail": "No memory 'nope' in room 'demo'"})
    result = runner.invoke(app, ["memory", "history", "nope"])
    assert result.exit_code == 1
    assert "has no versions" in result.output


def test_get_version_reads_that_version(hub: StandInHub) -> None:
    hub.answer = lambda _r: memory_read("context/plan", value={"text": "old text"}, version=1)
    result = runner.invoke(app, ["memory", "get", "context/plan", "--version", "1"])
    assert result.exit_code == 0, result.output
    [sent] = hub.sent("GET", "/api/rooms/demo/memory-history/version")
    assert sent.url.params["version"] == "1"
    assert "old text" in result.output


def test_get_body_prints_the_text_alone(hub: StandInHub) -> None:
    hub.answer = lambda _r: memory_read(
        "context/plan",
        value={"text": PLAN, "logged_at": "2026-11-30T10:00:00Z", "category": "context"},
        episode="urn:mycelium:episode:demo:abc",
        version=7,
    )
    result = runner.invoke(app, ["memory", "get", "context/plan", "--body"])
    assert result.exit_code == 0, result.output
    assert result.output == PLAN + "\n"


def test_get_body_then_set_file_writes_the_same_body(hub: StandInHub, tmp_path: Path) -> None:
    hub.answer = lambda _r: memory_read("context/plan", value={"text": PLAN}, version=3)
    got = runner.invoke(app, ["memory", "get", "context/plan", "--body"])
    saved = tmp_path / "plan.md"
    saved.write_text(got.output)

    hub.answer = lambda _r: (201, [memory_read("context/plan", value={"text": PLAN}, version=4)])
    result = runner.invoke(app, ["memory", "set", "context/plan", "--file", str(saved)])
    assert result.exit_code == 0, result.output
    [sent] = hub.sent("POST", "/api/rooms/demo/memory")
    [item] = json.loads(sent.content)["items"]
    assert item["value"]["text"] == PLAN


def test_get_body_of_a_value_saved_with_a_last_newline_prints_it_once(hub: StandInHub) -> None:
    hub.answer = lambda _r: memory_read("context/plan", value={"text": PLAN + "\n"})
    result = runner.invoke(app, ["memory", "get", "context/plan", "--body"])
    assert result.output == PLAN + "\n"


def test_get_body_of_a_structured_memory_is_json_set_reads_back(hub: StandInHub) -> None:
    value = {"adapter": "claude_code", "notes": "plain"}
    hub.answer = lambda _r: memory_read("agents/alice", value=value)
    result = runner.invoke(app, ["memory", "get", "agents/alice", "--body"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == value


def test_get_body_refuses_other_forms(hub: StandInHub) -> None:
    result = runner.invoke(app, ["memory", "get", "k", "--body", "--raw"])
    assert result.exit_code == 1
    assert hub.requests == []


def test_restore_sends_the_version_and_who(hub: StandInHub) -> None:
    hub.answer = lambda _r: memory_read("context/plan", version=5)
    result = runner.invoke(app, ["memory", "restore", "context/plan", "2"])
    assert result.exit_code == 0, result.output
    [sent] = hub.sent("POST", "/api/rooms/demo/memory-history/restore")
    assert json.loads(sent.content) == {"key": "context/plan", "version": 2, "created_by": "alice"}
    assert "v2's text again, as v5" in result.output


def test_restore_says_why_the_hub_refused(hub: StandInHub) -> None:
    hub.answer = lambda _r: (
        409,
        {"detail": "Version 2 is already the current version of 'context/plan'"},
    )
    result = runner.invoke(app, ["memory", "restore", "context/plan", "2"])
    assert result.exit_code == 1
    assert "already the current version" in result.output


def test_rm_names_who_deleted_it(hub: StandInHub) -> None:
    hub.answer = lambda r: httpx.Response(204, request=r)
    result = runner.invoke(app, ["memory", "rm", "context/plan", "--force"])
    assert result.exit_code == 0, result.output
    [sent] = hub.sent("DELETE", "/api/rooms/demo/memory/context/plan")
    assert sent.url.params["by"] == "alice"
