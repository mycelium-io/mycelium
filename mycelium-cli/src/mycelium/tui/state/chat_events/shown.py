# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Which kind of event an entry is, and whether the room's chat shows it, as
the app's ``chatEventKindOf`` and ``shownInChat`` decide (``lib/chat-events.ts``).

What was said always shows, unless it's the line a conductor run opens with
and the room has ``run-started`` off. Everything else is of a kind the room
chooses, and shows when the room has that kind on, or of none, and never
shows: a memory saved under a prefix the contract leaves out, or a notice no
kind names (the verifier's check)."""

from __future__ import annotations

from mycelium.tui.state.chat_events import kinds
from mycelium.tui.state.model import Entry, Notice, Ping, Raised, RoomSettings, Said, Saved

#: What coordination raises into the chat, as its kind.
_RAISED = {
    "coordination_join": "member-joined",
    "coordination_leave": "member-left",
    "coordination_consensus": "run-finished",
}


def kind_of(entry: Entry) -> str | None:
    """The kind of event ``entry`` is, when it's one a room chooses to show;
    None for what was said and for what never gets a line."""
    match entry:
        case Ping():
            return "thread-message"
        case Notice(subkind="upstream"):
            return kinds.PULL_REQUEST.get(entry.change or "")
        case Notice():
            return entry.subkind if entry.subkind in kinds.BOARD else None
        case Saved():
            return _saved(entry)
        case Raised():
            return _RAISED.get(entry.type)
        case Said(opens_run=True):
            return "run-started"
    return None


def _saved(saved: Saved) -> str | None:
    key = str(saved.key)
    if key.startswith(kinds.MEMORY_NOT_IN_CHAT):
        return None
    if key.startswith(kinds.SETTINGS_PREFIX):
        return "setting-changed"
    if key.startswith(kinds.UPLOADS_PREFIX):
        return "file-uploaded"
    return "memory-created" if saved.created else "memory-updated"


def in_chat(entry: Entry, settings: RoomSettings) -> bool:
    """Whether the room's chat has a line for ``entry``, by its kind alone:
    a message in a thread, or a ping from a thread started from a message,
    is the caller's to leave out."""
    kind = kind_of(entry)
    if kind is None:
        return isinstance(entry, Said)
    return settings.shows(kind)
