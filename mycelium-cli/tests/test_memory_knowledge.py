# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the team learned, from the CLI: ``memory set --kind``, ``memory graph``,
``memory settle``.

The hub is a stand-in at httpx's transport, answering with the shapes it really
sends (the typed client parses them against ``openapi.json``).
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from mycelium.cli import app
from mycelium.knowledge_view import lines
from tests.conftest import StandInHub, install_stand_in_hub

runner = CliRunner()

TASK = "work/pin-strcase-utils"
GRAPH = {
    "tasks": [
        {"key": TASK, "title": "Pin strcase-utils"},
        {"key": "work/rotate-ci-tokens", "title": "Rotate CI tokens"},
    ],
    "memories": [
        {
            "key": "audit/tuesday-ci-log",
            "kind": "fact",
            "title": "The nightly build resolved 4.1.3 on Tuesday",
            "by": "builder",
            "task": TASK,
            "open": False,
            "derived_from": [],
            "relates_to": [],
            "tags": [],
            "updated_at": "",
            "in_task": True,
        },
        {
            "key": "audit/lockfile-blame",
            "kind": "dead-end",
            "title": "The lockfile pinned a bad version",
            "by": "builder:retry",
            "task": TASK,
            "open": False,
            "derived_from": ["audit/tuesday-ci-log"],
            "relates_to": [],
            "tags": [],
            "updated_at": "",
            "in_task": True,
        },
        {
            "key": "audit/nightly-ignores-lockfile",
            "kind": "finding",
            "title": "The nightly build ignores the lockfile",
            "by": "builder:retry",
            "task": TASK,
            "open": True,
            "derived_from": ["audit/tuesday-ci-log"],
            "relates_to": [],
            "tags": ["flaky"],
            "updated_at": "",
            "in_task": True,
        },
        {
            "key": "audit/tokens-in-env",
            "kind": "finding",
            "title": "The CI tokens were in the environment",
            "by": "builder",
            "task": "work/rotate-ci-tokens",
            "open": False,
            "derived_from": ["audit/nightly-ignores-lockfile"],
            "relates_to": [],
            "tags": [],
            "updated_at": "",
            "in_task": False,
        },
    ],
}


@pytest.fixture(autouse=True)
def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MYCELIUM_ROOM_ID", "dependencies")
    for name in ("MYCELIUM_API_URL", "MYCELIUM_AGENT_HANDLE", "HERDR_PANE_ID"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> StandInHub:
    return install_stand_in_hub(monkeypatch)


def _saved(request: httpx.Request) -> tuple[int, list]:
    item = json.loads(request.content)["items"][0]
    return 201, [
        {
            "id": str(uuid.uuid4()),
            "room_name": "dependencies",
            "key": item["key"],
            "value": item["value"],
            "created_by": item["created_by"],
            "version": 1,
            "created_at": "2026-11-16T10:00:00+00:00",
            "updated_at": "2026-11-16T10:00:00+00:00",
        }
    ]


def test_set_carries_what_was_learned_and_says_where_it_landed(hub: StandInHub):
    hub.answer = lambda r: _saved(r) if r.method == "POST" else GRAPH
    result = runner.invoke(
        app,
        [
            "memory",
            "set",
            "audit/nightly-ignores-lockfile",
            "The nightly build ignores the lockfile",
            "--kind",
            "finding",
            "--derived-from",
            "audit/tuesday-ci-log",
            "--task",
            TASK,
            "--open",
            "--as",
            "builder",
        ],
    )
    assert result.exit_code == 0, result.output
    (sent,) = hub.sent("POST", "/api/rooms/dependencies/memory")
    meta = json.loads(sent.content)["items"][0]["meta"]
    assert meta == {
        "kind": "finding",
        "task": TASK,
        "derived-from": ["audit/tuesday-ci-log"],
        "open": True,
    }
    out = " ".join(result.output.split())
    assert "A finding in Pin strcase-utils. It's open." in out
    assert "It came from The nightly build resolved 4.1.3 on Tuesday (builder)" in out


def test_a_bad_kind_is_the_hubs_refusal(hub: StandInHub):
    said = "A memory's kind is one of fact, finding, dead-end, not 'hunch'."
    hub.answer = lambda _r: (
        422,
        {"detail": {"error": "memory.learned_kind", "message": said, "key": "audit/x"}},
    )
    result = runner.invoke(
        app, ["memory", "set", "audit/x", "Something", "--kind", "hunch", "--as", "builder"]
    )
    assert result.exit_code == 1
    assert said in " ".join(result.output.split())


def test_graph_reads_a_task_as_a_tree_of_what_came_from_what(hub: StandInHub):
    hub.answer = lambda _r: GRAPH
    result = runner.invoke(app, ["memory", "graph", "--task", TASK])
    assert result.exit_code == 0, result.output
    (sent,) = hub.sent("GET", "/api/rooms/dependencies/knowledge")
    assert sent.url.params["task"] == TASK
    out = result.output.splitlines()
    assert out[0].split() == ["Pin", "strcase-utils", "3", "memories", "1", "open"]
    fact = next(i for i, ln in enumerate(out) if "resolved 4.1.3" in ln)
    dead = next(i for i, ln in enumerate(out) if "The lockfile pinned a bad version" in ln)
    # What came from the fact sits under it, indented.
    assert dead > fact
    assert out[dead].startswith("  dead end")
    assert "in Rotate CI tokens" in next(ln for ln in out if "CI tokens were" in ln)


def test_a_long_title_is_cut_to_a_line():
    long = "A finding written as one long paragraph " * 6
    graph = {"tasks": [], "memories": [{**GRAPH["memories"][0], "title": long}]}
    (line,) = [ln for ln in lines(graph) if "A finding written" in ln]
    assert "…" in line
    assert len(long) > 200 and line.count("A finding written") < 6


def test_an_empty_graph_says_how_to_start_one():
    out = lines({"tasks": [], "memories": []}, TASK)
    assert "Nothing learned here yet" in " ".join(out)


def test_settle(hub: StandInHub):
    settled = {**GRAPH["memories"][2], "open": False}
    hub.answer = lambda _r: settled
    result = runner.invoke(
        app, ["memory", "settle", "audit/nightly-ignores-lockfile", "--as", "builder"]
    )
    assert result.exit_code == 0, result.output
    (sent,) = hub.sent("POST", "/api/rooms/dependencies/knowledge/settle")
    assert json.loads(sent.content) == {"key": "audit/nightly-ignores-lockfile", "handle": "builder"}
    assert "Settled audit/nightly-ignores-lockfile" in result.output
