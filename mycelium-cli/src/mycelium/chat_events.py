# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a room's chat shows besides what's said in it: one choice per kind of
event, the room's ``chat-events`` setting (``contracts/chat-events.json``),
read off the wire frames ``room watch`` follows.

A watcher can bring its own choice (``room watch --events <file>``): the same
shape as the setting, a TOML or JSON file, checked against the kinds here
before anything connects. It wins over the room's for the kinds it names, for
that watcher alone. ``tests/test_chat_events_cli.py`` holds the table to the
contract.
"""

from __future__ import annotations

import json
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mycelium.message_format import envelope_of, notice_of, payload_data_of, ping_of

#: The room setting holding the room's choice: a map from a kind to its value.
SETTING = "chat-events"
THREAD_MESSAGES = "thread-message"

#: Each kind and the values it takes, its default first, in the contract's order.
KINDS: dict[str, tuple[str, ...]] = {
    "filed": ("on", "off"),
    "claimed": ("off", "on"),
    "released": ("off", "on"),
    "resolved": ("on", "off"),
    "blocked": ("off", "on"),
    "unblocked": ("off", "on"),
    "expired": ("off", "on"),
    "quiet": ("off", "on"),
    "floor": ("off", "on"),
    "thread-message": ("each", "latest", "off"),
    "pr-opened": ("on", "off"),
    "pr-review-requested": ("off", "on"),
    "pr-approved": ("off", "on"),
    "pr-changes-requested": ("off", "on"),
    "pr-ci-failed": ("on", "off"),
    "pr-ci-passed": ("off", "on"),
    "pr-merged": ("on", "off"),
    "pr-closed": ("off", "on"),
    "memory-created": ("on", "off"),
    "memory-updated": ("off", "on"),
    "setting-changed": ("off", "on"),
    "file-uploaded": ("on", "off"),
    "member-joined": ("on", "off"),
    "member-left": ("off", "on"),
    "run-started": ("on", "off"),
    "run-finished": ("on", "off"),
}

DEFAULTS: dict[str, str] = {kind: values[0] for kind, values in KINDS.items()}

#: A pull request notice's ``change``, as its kind.
PULL_REQUEST = {
    "opened": "pr-opened",
    "review_requested": "pr-review-requested",
    "approved": "pr-approved",
    "changes_requested": "pr-changes-requested",
    "ci_failed": "pr-ci-failed",
    "ci_passed": "pr-ci-passed",
    "merged": "pr-merged",
    "closed": "pr-closed",
}
BOARD = frozenset(
    {
        "filed",
        "claimed",
        "released",
        "resolved",
        "blocked",
        "unblocked",
        "expired",
        "quiet",
        "floor",
    }
)
#: Memory saves under these get no line (``not_in_chat.memory_prefixes``).
MEMORY_NOT_IN_CHAT = ("work/", "decisions/", "status/", "failed/", "agents/", "log/", "threads/")
#: What a bus frame's ``message_type`` is, when it's one of the kinds.
FRAMES = {
    "coordination_join": "member-joined",
    "coordination_leave": "member-left",
    "coordination_consensus": "run-finished",
}
#: Frames that only tell open views to refresh, never a line
#: (``not_in_chat.frame``); the event itself arrives as its own frame.
NOT_IN_CHAT_FRAMES = frozenset({"memory_changed", "schedule_changed", "message_interrupted"})

#: Never a line, whatever the room chose.
NONE = "none"


class EventsFileError(ValueError):
    """A ``--events`` file that can't be used, with the sentence that says why."""


def read_file(path: Path) -> dict[str, str]:
    """A watcher's own choice from a TOML or JSON file (by its extension), in
    the ``chat-events`` setting's shape, checked against the kinds."""
    suffix = path.suffix.lower()
    if suffix not in (".toml", ".json"):
        msg = f"{path}: an events file is .toml or .json, not {suffix or 'no extension'}"
        raise EventsFileError(msg)
    try:
        text = path.read_text()
    except OSError as err:
        msg = f"{path}: can't be read ({err.strerror or err})"
        raise EventsFileError(msg) from err
    try:
        data: Any = tomllib.loads(text) if suffix == ".toml" else json.loads(text)
    except (tomllib.TOMLDecodeError, json.JSONDecodeError) as err:
        msg = f"{path}: isn't valid {suffix[1:].upper()} ({err})"
        raise EventsFileError(msg) from err
    if not isinstance(data, dict):
        msg = f'{path}: should map each kind to its value, like thread-message = "off"'
        raise EventsFileError(msg)
    return checked(data, where=str(path))


def checked(choice: Mapping[str, Any], *, where: str) -> dict[str, str]:
    """``choice`` when every kind in it is one and takes its value; otherwise
    an error naming the first that isn't."""
    for kind, value in choice.items():
        if kind not in KINDS:
            msg = f"{where}: {kind!r} isn't a kind of chat event. Kinds: {', '.join(KINDS)}"
            raise EventsFileError(msg)
        if value not in KINDS[kind]:
            msg = f"{where}: {kind} takes {' or '.join(KINDS[kind])}, not {json.dumps(value)}"
            raise EventsFileError(msg)
    return {str(k): str(v) for k, v in choice.items()}


def room_choice(value: Any) -> dict[str, str]:
    """What the room's setting chose, leaving out anything it can't mean."""
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if k in KINDS and v in KINDS[k]}


@dataclass(frozen=True)
class Choice:
    """What this watcher shows: each kind's value, and whether it follows
    everything (``--all``)."""

    values: Mapping[str, str]
    everything: bool = False

    @classmethod
    def of(
        cls, room: Mapping[str, str], own: Mapping[str, str] | None, *, everything: bool
    ) -> Choice:
        """The defaults, then the room's choice (or, with ``--all``, every kind
        on), then this watcher's own file over both."""
        base = (
            {k: ("each" if k == THREAD_MESSAGES else "on") for k in KINDS}
            if everything
            else {**DEFAULTS, **room}
        )
        return cls({**base, **(own or {})}, everything=everything)

    def shows(self, kind: str | None) -> bool:
        """Whether a frame of ``kind`` gets a line; None (what was said) does.
        A frame the room's chat never shows (:data:`NONE`: a refresh frame, a
        board row's save, a verifier check) shows only with ``--all``, which
        follows everything; no file can name it, so none turns it off."""
        if kind is None:
            return True
        if kind == NONE:
            return self.everything
        return self.values.get(kind, "off") != "off"

    @property
    def thread_messages(self) -> str:
        return self.values[THREAD_MESSAGES]


def kind_of(msg: Mapping[str, Any], data: Any) -> str | None:
    """The kind of chat event a bus frame is; :data:`NONE` for a frame that
    never gets a line; None for what was said, which always does."""
    mtype = str(msg.get("message_type") or msg.get("type") or "")
    if mtype in FRAMES:
        return FRAMES[mtype]
    if mtype in NOT_IN_CHAT_FRAMES:
        return NONE
    if not isinstance(data, dict):
        return None
    if ping_of(data) is not None:
        return THREAD_MESSAGES
    if (notice := notice_of(data)) is not None:
        subkind = notice.get("subkind")
        if subkind == "upstream":
            return PULL_REQUEST.get(str(notice.get("change") or ""), NONE)
        return subkind if subkind in BOARD else NONE
    header = envelope_of(data).get("header") or {}
    if header.get("kind") == "knowledge":
        return _memory_kind(payload_data_of(data))
    conductor = payload_data_of(data).get("conductor")
    if isinstance(conductor, dict) and conductor.get("event") == "open":
        return "run-started"
    return None


def _memory_kind(saved: Mapping[str, Any]) -> str:
    key = saved.get("key")
    if not isinstance(key, str) or key.startswith(MEMORY_NOT_IN_CHAT):
        return NONE
    if key.startswith("settings/"):
        return "setting-changed"
    if key.startswith("uploads/"):
        return "file-uploaded"
    # Only a save that says it was made over no version made the memory.
    if "base_version" in saved and saved["base_version"] is None:
        return "memory-created"
    return "memory-updated"
