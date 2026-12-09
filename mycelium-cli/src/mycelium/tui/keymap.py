# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every key the TUI answers, in one table.

The bindings each widget installs and the list ``?`` shows are both read off
:data:`KEYS`, so a key can't work without being listed or be listed without
working. A view the TUI grows later gets a key under the ``ctrl+x`` leader.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from textual.binding import Binding, BindingType


class Where(StrEnum):
    """Which part of the window a key works in."""

    APP = "app"
    DRAFT = "draft"
    TIMELINE = "timeline"


@dataclass(frozen=True)
class Key:
    #: Textual's names for the keys, comma-separated.
    keys: str
    #: How the keys screen writes them.
    shown: str
    action: str
    #: What it does, for the keys screen.
    says: str
    where: Where


KEYS: tuple[Key, ...] = (
    Key("enter", "enter", "send", "send", Where.DRAFT),
    Key("ctrl+j,shift+enter", "ctrl+j", "newline", "new line (shift+enter where the terminal sends it)", Where.DRAFT),
    Key("ctrl+e", "ctrl+e", "edit", "write the draft in $EDITOR", Where.DRAFT),
    Key("alt+up", "alt+↑", "to_timeline", "move through the chat", Where.DRAFT),
    Key("up", "↑ ↓", "move(-1)", "move between messages", Where.TIMELINE),
    Key("down", "", "move(1)", "", Where.TIMELINE),
    Key("enter", "enter", "activate", "open a message, or the thread it names", Where.TIMELINE),
    Key("escape", "esc", "to_draft", "back to writing", Where.TIMELINE),
    Key("ctrl+o", "ctrl+o", "open_all", "open every folded message", Where.APP),
    Key("escape", "esc", "leave_thread", "leave a thread", Where.APP),
    Key("ctrl+r", "ctrl+r", "rooms", "switch room", Where.APP),
    Key("ctrl+t", "ctrl+t", "toggle_theme", "light or dark", Where.APP),
    Key("f1", "?", "keys", "these keys (? in an empty draft)", Where.APP),
    Key("ctrl+q", "ctrl+q", "quit", "quit", Where.APP),
)  # fmt: skip


def bindings(where: Where) -> list[BindingType]:
    """The bindings for one part of the window. The draft's go before the
    text area's own handling, which would otherwise take enter as a newline."""
    return [
        Binding(k.keys, k.action, k.says, show=False, priority=where is Where.DRAFT)
        for k in KEYS
        if k.where is where
    ]


def listed() -> list[tuple[str, str]]:
    """What the keys screen lists, in order: each key once, with what it does."""
    return [(k.shown, k.says) for k in KEYS if k.shown and k.says]
