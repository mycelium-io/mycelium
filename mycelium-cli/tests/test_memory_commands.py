# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Unit tests for ``mycelium memory`` (set / get / ls / search).

Node-free and file-free: every command resolves against the hub, so the API
``.sync_detailed`` functions are stubbed. The temp home (``isolated_home``) deliberately
holds no ``rooms/`` files — that is the point of the thin client, and the reads
below still return the hub's memories.
"""

from __future__ import annotations

import datetime
import json
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from mycelium.commands import memory as memory_cmd
from mycelium_backend_client.errors import UnexpectedStatus
from tests.hub_answers import ok

runner = CliRunner()

STAMP = datetime.datetime(2026, 6, 1, 12, 30, tzinfo=datetime.UTC)


@pytest.fixture(autouse=True)
def _home(isolated_home) -> None:
    """Every memory test runs under the temp ``~/.mycelium`` (no room files)."""


class _Client:
    def __enter__(self):
        return object()

    def __exit__(self, *_a):
        return False


@pytest.fixture(autouse=True)
def _hub(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(memory_cmd, "_get_client", lambda: _Client())


def _record(key: str, value: Any, **overrides: Any) -> dict[str, Any]:
    """A memory as the hub's list endpoint serializes it."""
    return {
        "id": str(uuid.uuid4()),
        "room_name": "demo",
        "key": key,
        "value": value,
        "created_by": "tester",
        "version": 1,
        "created_at": STAMP.isoformat(),
        "updated_at": STAMP.isoformat(),
        **overrides,
    }


def _memory_read(key: str, value: Any, **overrides: Any):
    from mycelium_backend_client.models import MemoryRead

    fields: dict[str, Any] = {
        "id": uuid.uuid4(),
        "room_name": "demo",
        "key": key,
        "value": value,
        "created_by": "tester",
        "version": 1,
        "created_at": STAMP,
        "updated_at": STAMP,
    }
    fields.update(overrides)
    return MemoryRead(**fields)


def _structured(**fields: Any):
    from mycelium_backend_client.models import MemoryReadValueType0

    return MemoryReadValueType0.from_dict(fields)


def _stub_get(monkeypatch: pytest.MonkeyPatch, result: Any) -> None:
    """Stub get-memory API; raise Exception if result is one."""

    def _sync(**_kw: Any):
        if isinstance(result, Exception):
            raise result
        return ok(result)

    monkeypatch.setattr(
        "mycelium_backend_client.api.memory.get_memory_api_rooms_room_name_memory_key_get.sync_detailed",
        _sync,
    )


def _stub_list(monkeypatch: pytest.MonkeyPatch, result: Any) -> list[dict[str, Any]]:
    """Stub list-memories API; return call kwargs."""
    from mycelium_backend_client.models import MemoryRead

    calls: list[dict[str, Any]] = []

    def _sync(**kwargs: Any):
        calls.append(kwargs)
        if isinstance(result, Exception):
            raise result
        return ok([MemoryRead.from_dict(r) for r in result])

    monkeypatch.setattr(
        "mycelium_backend_client.api.memory.list_memories_api_rooms_room_name_memory_get.sync_detailed",
        _sync,
    )
    return calls


def _stub_create(monkeypatch: pytest.MonkeyPatch) -> list:
    """Stub create-memories API; return captured batches."""
    captured: list = []

    def _sync(*, room_name: str, client, body):  # noqa: ANN001, ARG001
        captured.append(body)
        item = body.items[0]
        saved = _memory_read(item.key, item.value, room_name=room_name, created_by=item.created_by)
        return ok([saved], 201)

    monkeypatch.setattr(
        "mycelium_backend_client.api.memory.create_memories_api_rooms_room_name_memory_post.sync_detailed",
        _sync,
    )
    return captured


# ── set ──────────────────────────────────────────────────────────────────────


def test_memory_set_file_value_round_trips(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured = _stub_create(monkeypatch)
    spec = tmp_path / "spec.md"
    spec.write_text('# Spec\n\nLine "two" with quotes & newlines.\n', encoding="utf-8")

    result = runner.invoke(
        memory_cmd.app, ["set", "reference/spec", "--file", str(spec), "--room", "demo"]
    )
    assert result.exit_code == 0, result.output
    # Verbatim but for the newline the file ends with, which isn't the memory's.
    assert captured[0].items[0].value == spec.read_text(encoding="utf-8").rstrip("\n")


def test_memory_set_file_dash_reads_stdin(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _stub_create(monkeypatch)

    result = runner.invoke(
        memory_cmd.app,
        ["set", "context/notes", "-f", "-", "--room", "demo"],
        input="piped body\n",
    )
    assert result.exit_code == 0, result.output
    # context/ is a structured category, so the piped text lands in the value's text field
    assert captured[0].items[0].value["text"] == "piped body"


def test_memory_set_writes_a_nested_context_key(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _stub_create(monkeypatch)
    result = runner.invoke(
        memory_cmd.app, ["set", "context/foo/bar/baz", "hello", "--room", "demo"]
    )
    assert result.exit_code == 0, result.output
    assert captured[0].items[0].key == "context/foo/bar/baz"


@pytest.mark.parametrize(
    "key",
    [
        "context/API Notes/Q3",
        "decisions/Why We Chose X",
        "procedures/deploy/Blue-Green",
        "status/v2.deploy",
        "research/a/b/c",
        "failed/@ops-was-here",
    ],
)
def test_memory_set_sends_a_key_as_typed(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    """The CLI takes what the hub takes: capitals, spaces and folders reach it
    unchanged, and the hub decides."""
    captured = _stub_create(monkeypatch)
    result = runner.invoke(memory_cmd.app, ["set", key, "hello", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert captured[0].items[0].key == key


def test_a_category_key_keeps_its_value_wrapping(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _stub_create(monkeypatch)
    result = runner.invoke(memory_cmd.app, ["set", "context/API/Q3", "hello", "--room", "demo"])
    assert result.exit_code == 0, result.output
    value = captured[0].items[0].value
    assert (value["text"], value["category"]) == ("hello", "context")
    assert value["logged_at"]


@pytest.mark.parametrize("category", ["work", "decisions", "status", "failed"])
def test_a_board_rows_key_stays_one_name(monkeypatch: pytest.MonkeyPatch, category: str) -> None:
    """Every key under a board namespace is a row, so a nested one would file
    a row nobody asked for."""
    captured = _stub_create(monkeypatch)
    result = runner.invoke(memory_cmd.app, ["set", f"{category}/foo/bar", "hi", "--room", "demo"])
    said = " ".join(result.output.split())
    assert result.exit_code == 1
    assert f"Error: {category}/foo/bar can't have folders" in said
    assert f"Try {category}/foo-bar." in said
    assert ("board new" in said) == (category == "work")
    assert captured == []


@pytest.mark.parametrize("key", ["", "  ", "context\\notes", "context/"])
def test_memory_set_refuses_what_isnt_a_key(monkeypatch: pytest.MonkeyPatch, key: str) -> None:
    captured = _stub_create(monkeypatch)
    result = runner.invoke(memory_cmd.app, ["set", key, "hello", "--room", "demo"])
    assert result.exit_code == 1
    assert "isn't a memory key" in " ".join(result.output.split())
    assert captured == []


def test_memory_set_rejects_both_value_and_file(tmp_path: Path) -> None:
    spec = tmp_path / "spec.md"
    spec.write_text("body", encoding="utf-8")

    result = runner.invoke(
        memory_cmd.app, ["set", "reference/spec", "inline", "--file", str(spec), "--room", "demo"]
    )
    assert result.exit_code == 2
    assert "once" in result.output


def test_memory_set_rejects_neither_value_nor_file() -> None:
    result = runner.invoke(memory_cmd.app, ["set", "reference/spec", "--room", "demo"])
    assert result.exit_code == 2
    assert "--file" in result.output


def test_memory_set_takes_a_multiline_body(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _stub_create(monkeypatch)
    body = "# Notes\n\nFirst paragraph.\n\n- one\n- two\n"

    result = runner.invoke(
        memory_cmd.app, ["set", "reference/notes", "--body", body, "--room", "demo"]
    )
    assert result.exit_code == 0, result.output
    assert captured[0].items[0].value == body.rstrip("\n")


def test_memory_set_missing_file_errors(tmp_path: Path) -> None:
    result = runner.invoke(
        memory_cmd.app,
        ["set", "reference/spec", "--file", str(tmp_path / "nope.md"), "--room", "demo"],
    )
    assert result.exit_code == 2
    assert "cannot read" in result.output


# ── get ──────────────────────────────────────────────────────────────────────


def test_memory_get_reads_from_hub_without_local_files(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_get(monkeypatch, _memory_read("decisions/db", "we chose postgres"))

    result = runner.invoke(memory_cmd.app, ["get", "decisions/db", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "decisions/db" in result.output
    assert "we chose postgres" in result.output


BRACKETED = "see [[context/rubric]], [b]not bold[/b] and [red]"


def test_memory_get_prints_links_and_brackets_as_written(monkeypatch: pytest.MonkeyPatch) -> None:
    """A body is the author's text: Rich must not read `[[key]]` as markup and drop it."""
    _stub_get(monkeypatch, _memory_read("context/labels", BRACKETED))

    for flags in ([], ["--raw"]):
        result = runner.invoke(memory_cmd.app, ["get", "context/labels", *flags, "--room", "demo"])
        assert result.exit_code == 0, result.output
        assert BRACKETED in result.output


def test_memory_get_raw_adds_no_line_breaks(monkeypatch: pytest.MonkeyPatch) -> None:
    """`--raw` is the file's form, so a line longer than the terminal stays one line."""
    long_line = " ".join(f"word{i}" for i in range(60))
    _stub_get(monkeypatch, _memory_read("context/long", long_line))

    for flags in ([], ["--raw"]):
        result = runner.invoke(memory_cmd.app, ["get", "context/long", *flags, "--room", "demo"])
        assert result.exit_code == 0, result.output
        assert long_line in result.output


def test_memory_get_names_the_thread_and_the_verb_that_reaches_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#872: every memory carries a thread, and nothing else in the CLI says so."""
    _stub_get(
        monkeypatch,
        _memory_read(
            "context/api-shape",
            "the v1 routes",
            episode="urn:mycelium:episode:demo:c0ffee42",
        ),
    )

    result = runner.invoke(memory_cmd.app, ["get", "context/api-shape", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "c0ffee42" in result.output
    assert "board send context/api-shape" in result.output


def test_memory_get_says_nothing_about_a_thread_a_memory_does_not_have(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_get(monkeypatch, _memory_read("agents/sec", "a manifest"))

    result = runner.invoke(memory_cmd.app, ["get", "agents/sec", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "thread" not in result.output
    assert "board send" not in result.output


def test_memory_get_renders_structured_value(monkeypatch: pytest.MonkeyPatch) -> None:
    value = _structured(text="deploy is green", logged_at=STAMP.isoformat(), category="status")
    _stub_get(monkeypatch, _memory_read("status/deploy", value))

    result = runner.invoke(memory_cmd.app, ["get", "status/deploy", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "deploy is green" in result.output


def test_memory_get_renders_textless_structured_value_as_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _stub_get(monkeypatch, _memory_read("context/config", _structured(retries=3)))

    result = runner.invoke(memory_cmd.app, ["get", "context/config", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "retries" in result.output


def test_memory_get_raw_renders_markdown_form(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_get(
        monkeypatch,
        _memory_read("decisions/db", "we chose postgres", tags=["infra"], updated_by="other"),
    )

    result = runner.invoke(memory_cmd.app, ["get", "decisions/db", "--raw", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("---")
    assert "key: decisions/db" in result.output
    assert "created_by: tester" in result.output
    assert "we chose postgres" in result.output


def test_memory_get_raw_carries_unmanaged_frontmatter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The raw view is the file's form, so what --meta wrote shows up in it."""
    from mycelium_backend_client.models import MemoryReadMetaType0

    _stub_get(
        monkeypatch,
        _memory_read(
            "work/x",
            "blocked on the assignment seam",
            meta=MemoryReadMetaType0.from_dict({"status": "open", "owner": "@julia"}),
        ),
    )

    result = runner.invoke(memory_cmd.app, ["get", "work/x", "--raw", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "status: open" in result.output
    assert "owner: '@julia'" in result.output


def test_memory_get_missing_key_exits_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_get(monkeypatch, UnexpectedStatus(404, b'{"detail":"Memory not found"}'))

    result = runner.invoke(memory_cmd.app, ["get", "nope", "--room", "demo"])
    assert result.exit_code == 1
    assert "Not found" in result.output


def test_memory_get_unreachable_hub_reports_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_get(monkeypatch, httpx.ConnectError("connection refused"))

    result = runner.invoke(memory_cmd.app, ["get", "decisions/db", "--room", "demo"])
    assert result.exit_code == 1
    assert "can't reach the hub at" in result.output
    assert result.exception is None or isinstance(result.exception, SystemExit)


def test_memory_get_hub_error_status_reports_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_get(monkeypatch, UnexpectedStatus(500, b"boom"))

    result = runner.invoke(memory_cmd.app, ["get", "decisions/db", "--room", "demo"])
    assert result.exit_code == 1
    assert "HTTP 500" in result.output


def test_memory_set_403_surfaces_backend_detail(monkeypatch: pytest.MonkeyPatch) -> None:
    """A 403 from the hub must show the backend's ``detail`` message, not just the code."""
    detail_msg = (
        "handle 'cli-user' is not the authenticated principal '@julvalen@cisco.com' "
        "and has granted it no access; add 'julvalen@cisco.com' to that handle's "
        "owner or allow_from to act on its behalf."
    )

    def _sync(**_kw: Any):
        import json

        raise UnexpectedStatus(403, json.dumps({"detail": detail_msg}).encode())

    monkeypatch.setattr(
        "mycelium_backend_client.api.memory.create_memories_api_rooms_room_name_memory_post.sync_detailed",
        _sync,
    )

    result = runner.invoke(memory_cmd.app, ["set", "context/notes", "hello", "--room", "demo"])
    assert result.exit_code == 1
    assert "HTTP 403" in result.output
    assert "cli-user" in result.output
    assert "julvalen@cisco.com" in result.output


# ── ls ───────────────────────────────────────────────────────────────────────


def test_memory_ls_lists_from_hub_without_local_files(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_list(
        monkeypatch,
        [_record("decisions/db", "postgres"), _record("decisions/lang", "python")],
    )

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "2 memories" in result.output
    assert "decisions/db" in result.output
    assert "postgres" in result.output


def test_memory_ls_forwards_prefix_and_limit_to_hub(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_list(monkeypatch, [_record("decisions/db", "postgres")])

    result = runner.invoke(memory_cmd.app, ["ls", "decisions/", "--room", "demo", "-n", "5"])
    assert result.exit_code == 0, result.output
    assert calls[0]["prefix"] == "decisions/"
    assert calls[0]["limit"] == 5
    assert calls[0]["room_name"] == "demo"


def test_memory_ls_renders_structured_values(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_list(
        monkeypatch,
        [_record("status/sprint", {"text": "green", "logged_at": "x", "category": "status"})],
    )

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "green" in result.output


def test_memory_ls_empty_prints_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_list(monkeypatch, [])

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "No memories found" in result.output


def test_memory_ls_unknown_room_reports_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_list(monkeypatch, UnexpectedStatus(404, b'{"detail":"Room not found"}'))

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "ghost"])
    assert result.exit_code == 1
    assert "ghost" in result.output


def test_memory_ls_unreachable_hub_reports_cleanly(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_list(monkeypatch, httpx.ConnectError("connection refused"))

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "demo"])
    assert result.exit_code == 1
    assert "can't reach the hub at" in result.output


def test_memory_category_view_reads_from_hub(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_list(monkeypatch, [_record("decisions/db", "postgres")])

    result = runner.invoke(memory_cmd.app, ["decisions", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert calls[0]["prefix"] == "decisions/"
    # the category prefix is stripped in the table
    assert "postgres" in result.output


# ── search ───────────────────────────────────────────────────────────────────


def test_memory_search_renders_backend_results(monkeypatch: pytest.MonkeyPatch) -> None:
    from mycelium_backend_client.models import MemorySearchResponse, MemorySearchResult

    mem = _memory_read("decisions/db", "postgres", content_text="we chose postgres for durability")
    resp = MemorySearchResponse(results=[MemorySearchResult(memory=mem, similarity=0.91)], total=1)
    monkeypatch.setattr(
        "mycelium_backend_client.api.memory."
        "search_memories_api_rooms_room_name_memory_search_post.sync_detailed",
        lambda **_kw: ok(resp),
    )

    result = runner.invoke(memory_cmd.app, ["search", "database choice", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "decisions/db" in result.output
    assert "0.910" in result.output
    assert "we chose postgres" in result.output


@pytest.mark.parametrize("args", [[], ["--limit", "8"]])
def test_memory_search_sends_a_limit_the_hub_takes(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    """Without --limit the search sends the command's default, never null: the
    hub's request model (as openapi.json gives it) takes a whole number only."""
    from pathlib import Path

    from mycelium_backend_client.models import MemorySearchResponse

    spec = json.loads((Path(__file__).resolve().parents[2] / "openapi.json").read_text())
    limit = spec["components"]["schemas"]["MemorySearchRequest"]["properties"]["limit"]
    sent: list[dict] = []

    def search(**kw: object):  # noqa: ANN202
        sent.append(kw["body"].to_dict())  # ty: ignore[unresolved-attribute]
        return ok(MemorySearchResponse(results=[], total=0))

    monkeypatch.setattr(
        "mycelium_backend_client.api.memory."
        "search_memories_api_rooms_room_name_memory_search_post.sync_detailed",
        search,
    )
    result = runner.invoke(memory_cmd.app, ["search", "rooms", "--room", "demo", *args])
    assert result.exit_code == 0, result.output
    (body,) = sent
    assert limit["type"] == "integer"
    assert isinstance(body["limit"], int)
    assert limit["minimum"] <= body["limit"] <= limit["maximum"]
    assert body["limit"] == (int(args[1]) if args else 5)


def test_memory_search_no_results(monkeypatch: pytest.MonkeyPatch) -> None:
    from mycelium_backend_client.models import MemorySearchResponse

    monkeypatch.setattr(
        "mycelium_backend_client.api.memory."
        "search_memories_api_rooms_room_name_memory_search_post.sync_detailed",
        lambda **_kw: ok(MemorySearchResponse(results=[], total=0)),
    )

    result = runner.invoke(memory_cmd.app, ["search", "nothing", "--room", "demo"])
    assert result.exit_code == 0, result.output
    assert "No matching memories found" in result.output


# ── --json ───────────────────────────────────────────────────────────────────


def test_memory_get_json(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_get(monkeypatch, _memory_read("decisions/db", "we chose postgres"))

    result = runner.invoke(memory_cmd.app, ["get", "decisions/db", "--room", "demo", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data["key"] == "decisions/db"
    assert data["value"] == "we chose postgres"


def test_memory_ls_json(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _stub_list(monkeypatch, [_record("decisions/db", "postgres")])

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "demo", "-l", "7", "--json"])
    assert result.exit_code == 0, result.output
    assert [m["key"] for m in json.loads(result.output)] == ["decisions/db"]
    assert calls[0]["limit"] == 7


def test_memory_ls_json_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    _stub_list(monkeypatch, [])

    result = runner.invoke(memory_cmd.app, ["ls", "--room", "demo", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == []


@pytest.mark.parametrize("category", ["status", "work", "decisions", "context", "procedures"])
def test_memory_category_view_json(monkeypatch: pytest.MonkeyPatch, category: str) -> None:
    calls = _stub_list(monkeypatch, [_record(f"{category}/x", "value")])

    result = runner.invoke(memory_cmd.app, [category, "--room", "demo", "--json"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)[0]["key"] == f"{category}/x"
    assert calls[0]["prefix"] == f"{category}/"


def test_memory_search_json(monkeypatch: pytest.MonkeyPatch) -> None:
    from mycelium_backend_client.models import MemorySearchResponse, MemorySearchResult

    mem = _memory_read("decisions/db", "postgres", content_text="we chose postgres")
    resp = MemorySearchResponse(results=[MemorySearchResult(memory=mem, similarity=0.91)], total=1)
    monkeypatch.setattr(
        "mycelium_backend_client.api.memory."
        "search_memories_api_rooms_room_name_memory_search_post.sync_detailed",
        lambda **_kw: ok(resp),
    )

    result = runner.invoke(memory_cmd.app, ["search", "db", "--room", "demo", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert data[0]["memory"]["key"] == "decisions/db"
    assert data[0]["similarity"] == 0.91


# ── rm ───────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("flag", ["--yes", "-y", "--force", "-f"])
def test_memory_rm_skips_the_prompt(monkeypatch: pytest.MonkeyPatch, flag: str) -> None:
    deleted: list[str] = []
    monkeypatch.setattr(
        "mycelium_backend_client.api.memory."
        "delete_memory_api_rooms_room_name_memory_key_delete.sync_detailed",
        lambda **kw: deleted.append(kw["key"]) or ok(None, 204),
    )

    result = runner.invoke(memory_cmd.app, ["rm", "decisions/db", "--room", "demo", flag])
    assert result.exit_code == 0, result.output
    assert deleted == ["decisions/db"]
