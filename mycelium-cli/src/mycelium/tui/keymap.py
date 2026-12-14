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
    #: A peek beside the chat, when it has the focus.
    PEEK = "peek"
    #: The key after ``ctrl+x``: which view to open.
    LEADER = "leader"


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
    #: Taken before the focused widget sees it: a key the draft would
    #: otherwise use (``ctrl+x`` cuts there).
    first: bool = False
    #: What the palette calls it; a key without one isn't listed there (it
    #: only means something in one part of the window).
    named: str = ""


KEYS: tuple[Key, ...] = (
    Key("enter", "enter", "send", "send", Where.DRAFT),
    Key("ctrl+j", "ctrl+j", "newline", "new line (or shift+enter)", Where.DRAFT),
    Key("tab", "tab", "complete", "pick from the @, [[ or / list (enter too)", Where.DRAFT),
    Key("shift+enter", "shift+enter", "complete_as('interrupt')", "@!name, interrupting (or type @!)", Where.DRAFT),
    Key("ctrl+enter,super+enter", "ctrl+enter", "complete_as('silent')", "@~name, waking no one (or type @~)", Where.DRAFT),
    Key("up", "↑ ↓", "offer(-1)", "move in the list, or ↑ into the chat", Where.DRAFT),
    Key("down", "", "offer(1)", "", Where.DRAFT),
    Key("escape", "esc", "dismiss", "close the list", Where.DRAFT),
    Key("alt+up", "alt+↑", "to_timeline", "into the chat from any line", Where.DRAFT),
    Key("right", "→", "right", "at the end, into the side panel", Where.DRAFT),
    Key("up", "↑ ↓", "move(-1)", "move between messages", Where.TIMELINE),
    Key("down", "", "move(1)", "", Where.TIMELINE),
    Key("enter", "enter", "activate", "a line's links and actions", Where.TIMELINE),
    Key("right", "→", "to_peek", "into the side panel", Where.TIMELINE),
    Key("escape", "esc", "to_draft", "back to writing", Where.TIMELINE),
    Key("up", "↑ ↓", "move(-1)", "move between rows", Where.PEEK),
    Key("down", "", "move(1)", "", Where.PEEK),
    Key("enter", "enter", "activate", "open a row's thread, or a link's page", Where.PEEK),
    Key("left_square_bracket", "[", "link", "a [[link]] to the row in the draft", Where.PEEK),
    Key("pageup", "pgup pgdn", "page_up", "scroll a long page", Where.PEEK),
    Key("pagedown", "", "page_down", "", Where.PEEK),
    Key("left", "←", "to_chat", "back to the chat, peek open", Where.PEEK),
    Key("tab", "tab", "to_draft", "back to writing, peek open", Where.PEEK),
    Key("escape", "esc", "close", "back a page, or close the peek", Where.PEEK),
    Key("b", "b", "board", "the board, beside the chat", Where.LEADER, named="Show the board"),
    Key("m", "m", "memory", "a memory's page, picked by name", Where.LEADER, named="Open a memory"),
    Key("a", "a", "agents", "who's here, and their terminals", Where.LEADER, named="Show who's here"),
    Key("c", "c", "schedules", "each agent's check-ins", Where.LEADER, named="Show the schedules"),
    Key("l", "l", "links", "what the room's messages linked to", Where.LEADER, named="Show the links"),
    Key("slash", "/", "find", "the room's messages, or the thread's", Where.LEADER, named="Find in this room"),
    Key("s", "s", "stream", "everything that happens, beside the chat", Where.LEADER, named="Show the stream"),
    Key("t", "t", "threads", "a task's thread, picked by name", Where.LEADER, named="Open a task's thread"),
    Key("f", "f", "files", "a [[link]] to a file, in the draft", Where.LEADER, named="Link a file"),
    Key("at", "@", "people", "someone to @mention, in the draft", Where.LEADER, named="Mention someone"),
    Key("e", "e", "edit", "the draft, in $EDITOR", Where.LEADER, named="Write the draft in your editor"),
    Key("ctrl+x", "", "leader", "", Where.APP, first=True),
    Key("ctrl+p", "ctrl+p", "palette", "every command, by name", Where.APP, first=True),
    Key("ctrl+r", "ctrl+r", "rooms", "switch room", Where.APP, named="Switch room"),
    Key("ctrl+f", "ctrl+f", "search", "search everything", Where.APP, named="Search everything"),
    Key("ctrl+o", "ctrl+o", "open_all", "open every folded message", Where.APP, named="Open every folded message"),
    Key("escape", "esc", "leave_thread", "leave a thread", Where.APP, named="Leave the thread"),
    Key("ctrl+t", "ctrl+t", "toggle_theme", "light or dark", Where.APP, named="Switch light or dark"),
    Key("f1", "?", "keys", "these keys (? in an empty draft)", Where.APP, named="Show every key"),
    Key("ctrl+q", "ctrl+q", "quit", "quit", Where.APP, named="Quit"),
)  # fmt: skip


def bindings(where: Where) -> list[BindingType]:
    """The bindings for one part of the window. The draft's go before the
    text area's own handling, which would otherwise take enter as a newline."""
    return [
        Binding(k.keys, k.action, k.says, show=False, priority=k.first or where is Where.DRAFT)
        for k in KEYS
        if k.where is where
    ]


#: How the keys screen heads each part of the table, in the order it lists them.
HEADINGS: dict[Where, str] = {
    Where.APP: "Anywhere",
    Where.LEADER: "After ctrl+x",
    Where.DRAFT: "Writing",
    Where.TIMELINE: "In the chat  (↑)",
    Where.PEEK: "In a peek",
}


def listed() -> list[tuple[str, list[tuple[str, str]]]]:
    """What the keys screen lists: each part of the window under its heading,
    with each key once and what it does there."""
    return [
        (heading, [(k.shown, k.says) for k in KEYS if k.where is where and k.shown and k.says])
        for where, heading in HEADINGS.items()
    ]


def leading() -> list[Key]:
    """The keys that may follow ``ctrl+x``, each naming a view's app action."""
    return [k for k in KEYS if k.where is Where.LEADER]


def commands() -> list[tuple[str, str, str]]:
    """What the palette lists: each command's name, its key as you'd press it
    (``ctrl+x b`` for one after the leader), and its action."""
    leader = next(k.shown or "ctrl+x" for k in KEYS if k.action == "leader")
    return [
        (k.named, f"{leader} {k.shown}" if k.where is Where.LEADER else k.shown, k.action)
        for k in KEYS
        if k.named
    ]
