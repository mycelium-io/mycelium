# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Publish the values a response can carry as an open set.

A response field typed as a ``Literal`` is published by FastAPI as a closed
``enum``, and the generated client refuses a value outside it. So a hub that
adds a board state or a waiting kind would break every client already
installed on the first response carrying the new value, not just the feature
that added it.

Every enum reachable from a response is published as "one of these, or any
string" instead (``anyOf: [{enum: [...]}, {type: string}]``). The known values
stay in the spec as the first branch, and a generated client parses a known
value to its enum and returns an unknown one as a plain string. Schemas only a
request reaches keep their closed enum. Request validation is unchanged either
way: the hub validates against its pydantic models, not this document.
"""

from __future__ import annotations

from typing import Any

_REF = "#/components/schemas/"


def _refs(node: Any) -> set[str]:
    """Every schema name ``node`` refers to, directly."""
    if isinstance(node, dict):
        found = set()
        ref = node.get("$ref")
        if isinstance(ref, str) and ref.startswith(_REF):
            found.add(ref.removeprefix(_REF))
        for value in node.values():
            found |= _refs(value)
        return found
    if isinstance(node, list):
        return set().union(*(_refs(value) for value in node)) if node else set()
    return set()


def _response_schemas(spec: dict[str, Any]) -> set[str]:
    """The schema names a response reaches, following refs all the way down."""
    schemas = spec.get("components", {}).get("schemas", {})
    todo = set()
    for item in spec.get("paths", {}).values():
        for operation in item.values():
            if isinstance(operation, dict):
                todo |= _refs(operation.get("responses", {}))
    seen: set[str] = set()
    while todo:
        name = todo.pop()
        if name in seen or name not in schemas:
            continue
        seen.add(name)
        todo |= _refs(schemas[name]) - seen
    return seen


def _known(node: Any) -> list[Any] | None:
    """The values a closed string field allows (a one-value ``Literal`` is a
    ``const``), or None for anything else."""
    if not isinstance(node, dict) or node.get("type") != "string":
        return None
    if isinstance(node.get("enum"), list):
        return node["enum"]
    return [node["const"]] if "const" in node else None


def _open(node: Any) -> Any:
    """``node`` with every closed string enum in it opened."""
    if isinstance(node, list):
        return [_open(value) for value in node]
    if not isinstance(node, dict):
        return node
    values = _known(node)
    if values is not None:
        known = {"type": "string", "enum": values}
        # The generator names an enum after its title, so carrying the field's
        # title onto it leaves the generated class named as it was.
        if "title" in node:
            known["title"] = node["title"]
        rest = {key: value for key, value in node.items() if key not in ("type", "enum", "const")}
        return {"anyOf": [known, {"type": "string"}], **rest}
    opened = {key: _open(value) for key, value in node.items()}
    union = opened.get("anyOf")
    if isinstance(union, list):
        # An optional enum is already a union: open it in place rather than
        # nesting a second one inside it.
        flat: list[Any] = []
        for branch in union:
            parts = branch.get("anyOf") if isinstance(branch, dict) and len(branch) == 1 else None
            flat.extend(parts if isinstance(parts, list) else [branch])
        opened["anyOf"] = flat
    return opened


def open_response_enums(spec: dict[str, Any]) -> dict[str, Any]:
    """Open every string enum a response can carry; changes ``spec`` in place."""
    schemas = spec.get("components", {}).get("schemas", {})
    for name in _response_schemas(spec):
        schemas[name] = _open(schemas[name])
    for item in spec.get("paths", {}).values():
        for operation in item.values():
            if isinstance(operation, dict) and "responses" in operation:
                operation["responses"] = _open(operation["responses"])
    return spec
