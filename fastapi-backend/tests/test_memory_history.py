# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every version of a memory is retained: history, a past version's read, restore."""

import json

import pytest
from httpx import AsyncClient

from app.services import memory_history
from app.services.filesystem import get_room_dir, write_memory_file


@pytest.fixture(autouse=True)
def _no_model(monkeypatch):
    # A restore embeds its text like any write; no model is loaded here.
    monkeypatch.setattr("app.routes.memory.embed_text", lambda _text: None)


async def _write(client, room, key, value, by="alice"):
    resp = await client.post(
        f"/api/rooms/{room}/memory",
        json={"items": [{"key": key, "value": value, "created_by": by, "embed": False}]},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()[0]


async def _history(client, room, key):
    return await client.get(f"/api/rooms/{room}/memory-history", params={"key": key})


@pytest.mark.asyncio
async def test_every_write_retains_the_version_it_replaced(client: AsyncClient):
    await client.post("/api/rooms", json={"name": "hist"})
    await _write(client, "hist", "notes/plan", "# Plan\n\nOne\n\nTwo", by="alice")
    await _write(client, "hist", "notes/plan", "# Plan\n\nOne", by="bob")
    await _write(client, "hist", "notes/plan", "# Plan", by="carol")

    resp = await _history(client, "hist", "notes/plan")
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_version"] == 3
    versions = body["versions"]
    assert [v["version"] for v in versions] == [1, 2, 3]
    assert [v["by"] for v in versions] == ["alice", "bob", "carol"]
    assert [v["state"] for v in versions] == ["replaced", "replaced", "current"]
    assert [v["ended_by"] for v in versions] == ["bob", "carol", None]
    assert [v["lines"] for v in versions] == [5, 3, 1]
    assert versions[0]["bytes"] == len(b"# Plan\n\nOne\n\nTwo")

    old = await client.get(
        "/api/rooms/hist/memory-history/version", params={"key": "notes/plan", "version": 1}
    )
    assert old.status_code == 200
    assert old.json()["value"] == {"text": "# Plan\n\nOne\n\nTwo"}
    assert old.json()["version"] == 1
    assert old.json()["updated_by"] == "alice"

    current = await client.get(
        "/api/rooms/hist/memory-history/version", params={"key": "notes/plan", "version": 3}
    )
    assert current.json()["value"] == {"text": "# Plan"}


@pytest.mark.asyncio
async def test_restore_writes_the_text_back_as_a_new_version(client: AsyncClient):
    await client.post("/api/rooms", json={"name": "rest"})
    await _write(client, "rest", "notes/plan", "the whole plan")
    await _write(client, "rest", "notes/plan", "half", by="bob")

    resp = await client.post(
        "/api/rooms/rest/memory-history/restore",
        json={"key": "notes/plan", "version": 1, "created_by": "carol"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["version"] == 3
    assert resp.json()["updated_by"] == "carol"

    got = await client.get("/api/rooms/rest/memory/notes/plan")
    assert got.json()["value"] == {"text": "the whole plan"}
    # Nothing was rewritten: version 2 is still there to go back to.
    versions = (await _history(client, "rest", "notes/plan")).json()["versions"]
    assert [v["version"] for v in versions] == [1, 2, 3]


@pytest.mark.asyncio
async def test_restore_refuses_the_current_version_and_a_missing_one(client: AsyncClient):
    await client.post("/api/rooms", json={"name": "refuse"})
    await _write(client, "refuse", "k", "one")
    same = await client.post(
        "/api/rooms/refuse/memory-history/restore",
        json={"key": "k", "version": 1, "created_by": "a"},
    )
    assert same.status_code == 409
    missing = await client.post(
        "/api/rooms/refuse/memory-history/restore",
        json={"key": "k", "version": 7, "created_by": "a"},
    )
    assert missing.status_code == 404


@pytest.mark.asyncio
async def test_a_deleted_memory_can_be_restored_with_its_frontmatter_and_thread(
    client: AsyncClient,
):
    await client.post("/api/rooms", json={"name": "del"})
    resp = await client.post(
        "/api/rooms/del/memory",
        json={
            "items": [
                {
                    "key": "notes/gone",
                    "value": "keep me",
                    "created_by": "alice",
                    "embed": False,
                    "meta": {"expandable": True},
                }
            ]
        },
    )
    episode = resp.json()[0]["episode"]
    assert (
        await client.delete("/api/rooms/del/memory/notes/gone", params={"by": "bob"})
    ).status_code == 204

    body = (await _history(client, "del", "notes/gone")).json()
    assert body["current_version"] is None
    assert body["versions"][-1]["state"] == "deleted"
    assert body["versions"][-1]["ended_by"] == "bob"

    restored = await client.post(
        "/api/rooms/del/memory-history/restore",
        json={"key": "notes/gone", "version": 1, "created_by": "carol"},
    )
    assert restored.status_code == 200, restored.text
    got = restored.json()
    assert got["value"] == {"text": "keep me"}
    assert got["version"] == 2
    assert got["episode"] == episode
    assert got["meta"] == {"expandable": True}


@pytest.mark.asyncio
async def test_a_key_made_again_after_a_delete_carries_on_its_versions(client: AsyncClient):
    await client.post("/api/rooms", json={"name": "again"})
    await _write(client, "again", "k", "one")
    await _write(client, "again", "k", "two")
    await client.delete("/api/rooms/again/memory/k")
    made = await _write(client, "again", "k", "three")
    assert made["version"] == 3
    versions = (await _history(client, "again", "k")).json()["versions"]
    assert [(v["version"], v["state"]) for v in versions] == [
        (1, "replaced"),
        (2, "deleted"),
        (3, "current"),
    ]


@pytest.mark.asyncio
async def test_history_of_an_unknown_key_is_404(client: AsyncClient):
    await client.post("/api/rooms", json={"name": "none"})
    assert (await _history(client, "none", "nope")).status_code == 404


def test_a_write_that_changes_nothing_retains_nothing(tmp_path):
    # A lease re-dated leaves its text and version as they were: no history line for it.
    write_memory_file(tmp_path, "work/x", "body", created_by="a", version=1)
    write_memory_file(tmp_path, "work/x", "body", created_by="a", version=1)
    assert memory_history.entries(tmp_path, "work/x") == []
    write_memory_file(tmp_path, "work/x", "body", created_by="a", version=2)
    assert [e.version for e in memory_history.entries(tmp_path, "work/x")] == [1]


def test_the_history_file_is_one_json_line_per_version(tmp_path):
    write_memory_file(tmp_path, "k", "one", created_by="a", version=1)
    write_memory_file(tmp_path, "k", "two", created_by="b", version=2)
    lines = (tmp_path / memory_history.HISTORY_FILENAME).read_text().splitlines()
    assert len(lines) == 1
    kept = json.loads(lines[0])
    assert kept["key"] == "k"
    assert kept["version"] == 1
    assert kept["by"] == "a"
    assert kept["replaced_by"] == "b"
    assert kept["text"].startswith("---\n")
    assert kept["text"].endswith("one\n")


def test_the_index_follows_lines_another_process_appended(tmp_path):
    write_memory_file(tmp_path, "k", "one", created_by="a", version=1)
    write_memory_file(tmp_path, "k", "two", created_by="a", version=2)
    assert len(memory_history.entries(tmp_path, "k")) == 1
    # A line written behind this process's back is read on the next look.
    path = tmp_path / memory_history.HISTORY_FILENAME
    with path.open("a") as f:
        f.write(json.dumps({"key": "k", "version": 5, "text": "x", "size": [1, 1]}) + "\n")
    assert [e.version for e in memory_history.entries(tmp_path, "k")] == [1, 5]
    entry = memory_history.find(tmp_path, "k", 1)
    assert entry is not None
    assert memory_history.text_of(tmp_path, entry).endswith("one\n")


def test_room_history_sits_beside_the_indexes():
    room_dir = get_room_dir("beside")
    write_memory_file(room_dir, "k", "one", created_by="a", version=1)
    write_memory_file(room_dir, "k", "two", created_by="a", version=2)
    assert (room_dir / ".history.jsonl").exists()
