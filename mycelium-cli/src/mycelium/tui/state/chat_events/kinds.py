# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every kind of event the room's chat can show, the TUI's copy of
``contracts/chat-events.json`` (``tests/tui/test_chat_events.py`` holds it to
the contract). The app's is ``lib/chat-events.ts``."""

from __future__ import annotations

from types import MappingProxyType

#: The room setting holding the room's choice: a map from a kind to its value.
SETTING = "chat-events"

#: Each kind and the values it takes, its default first.
_KINDS: dict[str, tuple[str, ...]] = {
    # Board
    "filed": ("on", "off"),
    "claimed": ("off", "on"),
    "released": ("off", "on"),
    "resolved": ("on", "off"),
    "blocked": ("off", "on"),
    "unblocked": ("off", "on"),
    "expired": ("off", "on"),
    "quiet": ("off", "on"),
    "floor": ("off", "on"),
    # Threads
    "thread-message": ("each", "latest", "off"),
    # Pull requests
    "pr-opened": ("on", "off"),
    "pr-review-requested": ("off", "on"),
    "pr-approved": ("off", "on"),
    "pr-changes-requested": ("off", "on"),
    "pr-ci-failed": ("on", "off"),
    "pr-ci-passed": ("off", "on"),
    "pr-merged": ("on", "off"),
    "pr-closed": ("off", "on"),
    # Memories
    "memory-created": ("on", "off"),
    "memory-updated": ("off", "on"),
    "setting-changed": ("off", "on"),
    "file-uploaded": ("on", "off"),
    # Members
    "member-joined": ("on", "off"),
    "member-left": ("off", "on"),
    # Runs
    "run-started": ("on", "off"),
    "run-finished": ("on", "off"),
}

#: The values each kind takes.
VALUES: MappingProxyType[str, frozenset[str]] = MappingProxyType(
    {kind: frozenset(values) for kind, values in _KINDS.items()}
)

#: Each kind's default: what a room that never set it shows.
DEFAULTS: MappingProxyType[str, str] = MappingProxyType(
    {kind: values[0] for kind, values in _KINDS.items()}
)

#: The board kinds: a board notice's subkind, by its own name.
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

#: A pull request notice's ``change``, as its kind.
PULL_REQUEST = MappingProxyType(
    {
        "opened": "pr-opened",
        "review_requested": "pr-review-requested",
        "approved": "pr-approved",
        "changes_requested": "pr-changes-requested",
        "ci_failed": "pr-ci-failed",
        "ci_passed": "pr-ci-passed",
        "merged": "pr-merged",
        "closed": "pr-closed",
    }
)

#: Memory saves under these get no line of their own: a board row's notices,
#: the members list, a run's own lines and the line under a message that
#: started a thread already say them (``not_in_chat.memory_prefixes``).
MEMORY_NOT_IN_CHAT = ("work/", "decisions/", "status/", "failed/", "agents/", "log/", "threads/")
#: A save under this is a setting changed, under that a file added.
SETTINGS_PREFIX = "settings/"
UPLOADS_PREFIX = "uploads/"
