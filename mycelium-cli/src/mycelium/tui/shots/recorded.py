# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A hub read once and kept, for the snapshot tests.

CI's Python job has no Node server, so the scenes run there on a recording of
the app's mock hub: every read the TUI made, kept as it was answered. Both
sides are ``httpx`` transports under the typed client, so the TUI's own reads,
parsing included, are what the snapshots test; only the wire is replayed.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

if TYPE_CHECKING:
    from pathlib import Path


def key(request: httpx.Request) -> str:
    """A request as the recording files it: method, path and sorted query."""
    query = urlencode(sorted(request.url.params.multi_items()))
    return f"{request.method} {request.url.path}" + (f"?{query}" if query else "")


class Recorder(httpx.BaseTransport):
    """Passes each request to the hub and keeps what it answered."""

    def __init__(self) -> None:
        self.inner = httpx.HTTPTransport()
        self.kept: dict[str, dict[str, Any]] = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        body = response.read()
        if request.method == "GET":
            self.kept[key(request)] = {
                "status": response.status_code,
                "body": json.loads(body) if body else None,
            }
        return httpx.Response(response.status_code, headers=response.headers, content=body)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(dict(sorted(self.kept.items())), indent=1, sort_keys=True)
        path.write_text(text + "\n", encoding="utf-8")


class Replay(httpx.BaseTransport):
    """Answers each read from a recording; anything it doesn't hold is a 404,
    and a write is refused, so a scene can't change what the next one sees."""

    def __init__(self, kept: dict[str, dict[str, Any]]) -> None:
        self.kept = kept

    @classmethod
    def load(cls, path: Path) -> Replay:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        found = self.kept.get(key(request))
        if found is None:
            return httpx.Response(404, json={"detail": f"not recorded: {key(request)}"})
        return httpx.Response(found["status"], json=found["body"])
