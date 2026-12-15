# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The values a response can carry are published as an open set.

A client generated from the spec refuses a value outside a closed enum, so a
closed one in a response breaks every installed client the day the hub adds a
value. Requests keep theirs: the hub validates them against its models.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.main import app
from app.open_enums import open_response_enums


def _spec(**schemas: Any) -> dict[str, Any]:
    ref = {"$ref": "#/components/schemas/Read"}
    return {
        "paths": {
            "/read": {
                "get": {"responses": {"200": {"content": {"application/json": {"schema": ref}}}}},
                "post": {
                    "requestBody": {
                        "content": {
                            "application/json": {"schema": {"$ref": "#/components/schemas/Write"}}
                        }
                    },
                    "responses": {},
                },
            }
        },
        "components": {"schemas": schemas},
    }


def _closed(node: Any, path: str = "") -> list[str]:
    """Where ``node`` still has a closed string field."""
    if isinstance(node, list):
        return [hit for i, value in enumerate(node) for hit in _closed(value, f"{path}[{i}]")]
    if not isinstance(node, dict):
        return []
    hits = []
    for key, value in node.items():
        if key == "anyOf" and isinstance(value, list):
            # A closed branch beside an open string is the open form.
            opened = any(b == {"type": "string"} for b in value)
            hits += [] if opened else _closed(value, f"{path}/anyOf")
            if opened:
                hits += [
                    h
                    for b in value
                    if b.get("type") != "string"
                    for h in _closed(b, f"{path}/anyOf")
                ]
        else:
            hits += _closed(value, f"{path}/{key}")
    if node.get("type") == "string" and ("enum" in node or "const" in node) and "anyOf" not in node:
        hits.append(path)
    return hits


def test_a_response_enum_becomes_one_of_these_or_any_string() -> None:
    spec = open_response_enums(
        _spec(
            Read={
                "properties": {
                    "state": {"type": "string", "enum": ["done", "open"], "title": "State"}
                }
            },
            Write={"properties": {"kind": {"type": "string", "enum": ["a", "b"]}}},
        )
    )
    state = spec["components"]["schemas"]["Read"]["properties"]["state"]
    assert state == {
        "anyOf": [
            {"type": "string", "enum": ["done", "open"], "title": "State"},
            {"type": "string"},
        ],
        "title": "State",
    }
    # Only a request reaches Write, so it stays closed.
    assert spec["components"]["schemas"]["Write"]["properties"]["kind"] == {
        "type": "string",
        "enum": ["a", "b"],
    }


def test_an_optional_enum_is_opened_in_place_and_a_const_too() -> None:
    spec = open_response_enums(
        _spec(
            Read={
                "properties": {
                    "kind": {
                        "anyOf": [{"type": "string", "enum": ["x", "y"]}, {"type": "null"}],
                        "title": "Kind",
                    },
                    "status": {"type": "string", "const": "complete"},
                    "nested": {"$ref": "#/components/schemas/Inner"},
                }
            },
            Inner={
                "properties": {
                    "tags": {"type": "array", "items": {"type": "string", "enum": ["p"]}}
                }
            },
            Write={},
        )
    )
    props = spec["components"]["schemas"]["Read"]["properties"]
    assert props["kind"]["anyOf"] == [
        {"type": "string", "enum": ["x", "y"]},
        {"type": "string"},
        {"type": "null"},
    ]
    assert props["status"]["anyOf"] == [
        {"type": "string", "enum": ["complete"]},
        {"type": "string"},
    ]
    # Reached through a ref from a response, so opened too.
    items = spec["components"]["schemas"]["Inner"]["properties"]["tags"]["items"]
    assert items["anyOf"][1] == {"type": "string"}


@pytest.fixture(scope="module")
def published() -> dict[str, Any]:
    return app.openapi()


def test_no_response_the_hub_publishes_has_a_closed_value(published) -> None:
    from app.open_enums import _response_schemas

    schemas = published["components"]["schemas"]
    closed = {name: _closed(schemas[name]) for name in _response_schemas(published)}
    assert {name: hits for name, hits in closed.items() if hits} == {}
    # The ones the task was filed about, by name.
    for name in ("BoardPart", "BoardEpic", "ClosedTask"):
        state = schemas[name]["properties"]["state"]
        assert state["anyOf"][0]["enum"] == ["done", "blocked", "waiting", "working", "open"]
    assert schemas["WaitingItem"]["properties"]["kind"]["anyOf"][1] == {"type": "string"}


def test_a_request_only_enum_stays_closed(published) -> None:
    message_type = published["components"]["schemas"]["MessageCreate"]["properties"]["message_type"]
    assert message_type["type"] == "string"
    assert "direct" in message_type["enum"]


def test_the_spec_is_opened_once(published) -> None:
    assert app.openapi() is published
    state = published["components"]["schemas"]["BoardPart"]["properties"]["state"]
    assert len(state["anyOf"]) == 2
