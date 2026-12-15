# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A hub read once and kept, for the snapshot tests.

CI's Python job has no Node server, so the scenes run there on a recording of
the app's mock hub: every read the TUI made, kept as it was answered. Both
sides are ``httpx`` transports under the typed client, so the TUI's own reads,
parsing included, are what the snapshots test; only the wire is replayed.

The recording is kept in pieces, so no file grows with every scene, no
answer is kept twice, and a change to one view's scenes rewrites only theirs:

- ``rooms/<room>.json``: what opening the room reads, which its scenes share;
- ``scenes/<scene>.json``: each read that scene makes beyond its room's
  opening (or that was answered differently), and which answer it got;
- ``reads/<id>.json``: those answers, each kept once and named for what it
  holds, however many scenes read it.

A scene is replayed from its room's file with its own reads on top
(:meth:`Replay.for_scene`). All three are recorded, never written by hand
(``python -m mycelium.tui.shots --record``).
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

import httpx

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from mycelium.tui.state.model import RoomName

#: A recording: each read's key, and how it was answered.
Kept = dict[str, dict[str, Any]]


def key(request: httpx.Request) -> str:
    """A request as the recording files it: method, path and sorted query."""
    query = urlencode(sorted(request.url.params.multi_items()))
    return f"{request.method} {request.url.path}" + (f"?{query}" if query else "")


class Recorder(httpx.BaseTransport):
    """Passes each request to the hub and keeps what it answered.

    ``heard`` is the whole recording's: a read already answered for one scene
    is answered the same for the next, never asked again. The mock dates its
    answers from when it's asked, so asked again a moment later the same read
    came back seconds different, and each scene kept its own copy. Answered
    once, the recording is one moment of the hub, as the replay is."""

    def __init__(self, heard: Kept | None = None) -> None:
        self.inner: httpx.BaseTransport = httpx.HTTPTransport()
        self.heard: Kept = {} if heard is None else heard
        self.kept: Kept = {}

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        if request.method != "GET":
            return self.inner.handle_request(request)
        asked = key(request)
        if asked not in self.heard:
            response = self.inner.handle_request(request)
            body = response.read()
            self.heard[asked] = {
                "status": response.status_code,
                "body": json.loads(body) if body else None,
            }
        answer = self.kept[asked] = self.heard[asked]
        return httpx.Response(answer["status"], json=answer["body"])


def beyond(kept: Kept, opening: Kept) -> Kept:
    """What a scene read that its room's opening didn't, or that it was answered
    differently: the part of its recording its own file keeps."""
    return {k: v for k, v in kept.items() if opening.get(k) != v}


def _text(value: object) -> str:
    return json.dumps(value, indent=1, sort_keys=True) + "\n"


def read_id(answer: dict[str, Any]) -> str:
    """What an answer is filed as: the start of the hash of what it holds, so
    the same answer is one file however many scenes read it."""
    return hashlib.sha256(_text(answer).encode()).hexdigest()[:16]


def save(where: Path, rooms: Mapping[RoomName, Kept], scenes: Mapping[str, Kept]) -> None:
    """Write each room's opening, each scene's reads and their answers under
    ``where``, and remove whatever is left from a room, scene or answer there
    is no longer."""
    files: dict[Path, object] = {}
    for room, kept in rooms.items():
        files[where / "rooms" / f"{room}.json"] = dict(sorted(kept.items()))
    for scene, kept in scenes.items():
        index = {k: read_id(answer) for k, answer in sorted(kept.items())}
        files[where / "scenes" / f"{scene}.json"] = index
        for k, answer in kept.items():
            files[where / "reads" / f"{index[k]}.json"] = answer
    for folder in ("rooms", "scenes", "reads"):
        (where / folder).mkdir(parents=True, exist_ok=True)
        for stale in set((where / folder).glob("*.json")) - set(files):
            stale.unlink()
    for path, value in files.items():
        path.write_text(_text(value), encoding="utf-8")


def _read(path: Path) -> Any:  # noqa: ANN401 - a recording's JSON
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


class Replay(httpx.BaseTransport):
    """Answers each read from a recording; anything it doesn't hold is a 404,
    and a write is refused, so a scene can't change what the next one sees."""

    def __init__(self, kept: Kept) -> None:
        self.kept = kept

    @classmethod
    def for_scene(cls, where: Path, room: RoomName, scene: str | None = None) -> Replay:
        """``room``'s opening, with ``scene``'s own reads on top; without a
        scene, the room as it opens."""
        kept: Kept = _read(where / "rooms" / f"{room}.json")
        if scene is not None:
            index: dict[str, str] = _read(where / "scenes" / f"{scene}.json")
            kept |= {k: _read(where / "reads" / f"{i}.json") for k, i in index.items()}
        return cls(kept)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        found = self.kept.get(key(request))
        if found is None:
            return httpx.Response(404, json={"detail": f"not recorded: {key(request)}"})
        return httpx.Response(found["status"], json=found["body"])
