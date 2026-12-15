# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a board notice says, in the words the app's timeline uses
(``noticeLabel`` in ``lib/threads.ts``), so a room reads the same in both."""

from __future__ import annotations

from mycelium.tui.state.model import Notice

#: What a pull request's change is called.
UPSTREAM = {
    "opened": "Pull request opened",
    "review_requested": "Review requested",
    "approved": "Approved",
    "changes_requested": "Changes requested",
    "ci_failed": "CI went red",
    "ci_passed": "CI went green",
    "merged": "Merged",
    "closed": "Closed",
}

#: What a filed row is called, by its board kind. A decision isn't a task.
FILED_AS = {
    "decision": "decision",
    "concern": "concern",
    "blocked": "blocker",
    "review": "task",
    "action": "task",
    "signal": "note",
}

_SAID = {
    "claimed": "Claimed",
    "released": "Released",
    "resolved": "Resolved",
    "blocked": "Blocked",
    "unblocked": "Unblocked",
    "expired": "Expired",
    "quiet": "Quiet",
    "floor": "Floor",
    "check": "Verifier",
}


def label(notice: Notice) -> str:
    if notice.subkind == "upstream":
        return UPSTREAM.get(notice.change or "", "Pull request")
    if notice.subkind == "filed":
        return f"New {FILED_AS.get(notice.kind or '', 'task')}"
    return _SAID.get(notice.subkind, notice.subkind)


def detail(notice: Notice) -> str | None:
    """Who a notice is about: a filed row by who it's for, an expired one by
    who let it drain, anything else by who moved it; a pull request by its ref."""
    if notice.subkind == "upstream":
        return notice.ref
    if notice.subkind == "filed" and notice.for_:
        return f"for @{notice.for_}"
    if notice.by:
        return f"{'held by' if notice.subkind == 'expired' else 'by'} @{notice.by}"
    return None


#: How a move went, by subkind (``lib/event-icons.ts``): the color its mark takes.
_TONES = {
    "filed": "green",
    "claimed": "accent",
    "released": "yellow",
    "resolved": "green",
    "blocked": "red",
    "unblocked": "green",
    "expired": "yellow",
    "quiet": "quiet",
    "floor": "accent",
    "check": "yellow",
}
_UPSTREAM_TONES = {
    "approved": "green",
    "changes_requested": "red",
    "ci_passed": "green",
    "ci_failed": "red",
    "merged": "green",
}
_FILED_TONES = {"blocked": "red", "concern": "yellow", "signal": "accent"}


def tone(notice: Notice) -> str:
    """``green``, ``accent``, ``yellow``, ``red`` or ``quiet``."""
    if notice.subkind == "upstream":
        return _UPSTREAM_TONES.get(notice.change or "", "accent")
    if notice.subkind == "filed":
        return _FILED_TONES.get(notice.kind or "", "green")
    return _TONES.get(notice.subkind, "accent")
