# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a room's chat shows: one choice per kind of event.

The room setting ``chat-events`` is a map from each kind of event to one of
its values (``on``/``off``, or ``each``/``latest``/``off`` for a thread's
messages). :data:`KINDS` is the hub's checked copy of
``contracts/chat-events.json``, which also says which event on the wire each
kind is and lists what never gets a chat line. A kind a room hasn't set reads
as its default, so a kind added later starts as its default everywhere.

It replaced three settings (``chat-board-moves``, ``chat-thread-messages``,
``chat-pr-changes``). A room that set one of those and not ``chat-events``
keeps its choice: :func:`from_retired` reads them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

SETTING = "chat-events"

ON_OFF = ("on", "off")


@dataclass(frozen=True)
class Kind:
    id: str
    group: str
    values: tuple[str, ...]
    default: str


def _on(group: str, kind_id: str, *, default: str = "off") -> Kind:
    return Kind(kind_id, group, ON_OFF, default)


#: Every kind, in the order the settings screen lists them.
KINDS: tuple[Kind, ...] = (
    _on("board", "filed", default="on"),
    _on("board", "claimed"),
    _on("board", "released"),
    _on("board", "resolved", default="on"),
    _on("board", "blocked"),
    _on("board", "unblocked"),
    _on("board", "expired"),
    _on("board", "quiet"),
    _on("board", "floor"),
    Kind("thread-message", "threads", ("each", "latest", "off"), "each"),
    _on("pull-requests", "pr-opened", default="on"),
    _on("pull-requests", "pr-review-requested"),
    _on("pull-requests", "pr-approved"),
    _on("pull-requests", "pr-changes-requested"),
    _on("pull-requests", "pr-ci-failed", default="on"),
    _on("pull-requests", "pr-ci-passed"),
    _on("pull-requests", "pr-merged", default="on"),
    _on("pull-requests", "pr-closed"),
    _on("memories", "memory-created", default="on"),
    _on("memories", "memory-updated"),
    _on("memories", "setting-changed"),
    _on("memories", "file-uploaded", default="on"),
    _on("members", "member-joined", default="on"),
    _on("members", "member-left"),
    _on("runs", "run-started", default="on"),
    _on("runs", "run-finished", default="on"),
)

BY_ID: dict[str, Kind] = {k.id: k for k in KINDS}

#: The settings ``chat-events`` replaced, and how each maps onto its kinds: a
#: set's options to kinds (each on when chosen, off when not), or a choice to
#: one kind.
RETIRED_SETS: dict[str, dict[str, str]] = {
    "chat-board-moves": {
        "filed": "filed",
        "claimed": "claimed",
        "released": "released",
        "blocked": "blocked",
        "unblocked": "unblocked",
        "expired": "expired",
        "resolved": "resolved",
    },
    "chat-pr-changes": {
        "opened": "pr-opened",
        "review_requested": "pr-review-requested",
        "approved": "pr-approved",
        "changes_requested": "pr-changes-requested",
        "ci_failed": "pr-ci-failed",
        "ci_passed": "pr-ci-passed",
        "merged": "pr-merged",
        "closed": "pr-closed",
    },
}
RETIRED_CHOICES: dict[str, str] = {"chat-thread-messages": "thread-message"}
RETIRED: tuple[str, ...] = (*RETIRED_SETS, *RETIRED_CHOICES)


class ChatEventsError(ValueError):
    """A ``chat-events`` value the table refuses; the message says why."""


def defaults() -> dict[str, str]:
    """Every kind at its default: what a room that set nothing shows."""
    return {k.id: k.default for k in KINDS}


def normalize(value: Any) -> dict[str, str]:
    """The kinds ``value`` sets, in the table's order, as the room stores
    them; or :class:`ChatEventsError` naming what isn't allowed. Only what the
    room set is stored, so a kind it never set follows its default, even if
    that default changes later (:func:`over_defaults` fills them in)."""
    if not isinstance(value, dict):
        msg = f"settings/{SETTING} takes a map from each kind of event to its value, not {value!r}"
        raise ChatEventsError(msg)
    unknown = [k for k in value if k not in BY_ID]
    if unknown:
        msg = (
            f"settings/{SETTING} has no kind {', '.join(map(str, unknown))}; "
            f"the kinds are {', '.join(BY_ID)}"
        )
        raise ChatEventsError(msg)
    for kind_id, chosen in value.items():
        kind = BY_ID[kind_id]
        if chosen not in kind.values:
            msg = f"settings/{SETTING}: {kind_id} takes {' or '.join(kind.values)}, not {chosen!r}"
            raise ChatEventsError(msg)
    return {k.id: str(value[k.id]) for k in KINDS if k.id in value}


def over_defaults(chosen: dict[str, str]) -> dict[str, str]:
    """Every kind: the room's choice where it made one, else the default."""
    return {k.id: chosen.get(k.id, k.default) for k in KINDS}


def from_retired(stored: dict[str, Any]) -> dict[str, str] | None:
    """The kinds a room chose with the settings ``chat-events`` replaced, over
    the defaults; None when it set none of them. ``stored`` maps a retired
    setting's id to the value its memory holds."""
    if not any(s in stored for s in RETIRED):
        return None
    out = defaults()
    for setting, by_option in RETIRED_SETS.items():
        chosen = stored.get(setting)
        if isinstance(chosen, list):
            for option, kind_id in by_option.items():
                out[kind_id] = "on" if option in chosen else "off"
    for setting, kind_id in RETIRED_CHOICES.items():
        chosen = stored.get(setting)
        if chosen in BY_ID[kind_id].values:
            out[kind_id] = str(chosen)
    return out
