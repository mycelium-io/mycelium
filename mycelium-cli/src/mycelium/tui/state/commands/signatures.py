# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What each command takes, and where the cursor is among its arguments
while it's being typed: the app's ``lib/composer-commands.ts``.

Each command declares its arguments in order, so the composer can draw the
signature over the draft with the one being typed lit, offer that argument's
values, and say which one is missing, from one list rather than a parser per
command. The last argument can take the rest of the line (``/task`` reads its
own grammar out of it).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

#: Where an argument's values come from (:mod:`.choices`).
type Source = Literal["harness", "folder", "machine", "engine", "memory-key", "agent", "timing"]


@dataclass(frozen=True)
class Arg:
    name: str
    #: What it is, said under the signature while it's being typed.
    about: str
    optional: bool = False
    #: Takes everything from here to the end of the message. Last argument only.
    rest: bool = False
    #: A new name rather than a reference: an ``@`` here names, it doesn't mention.
    names: bool = False
    choices: Source | None = None
    #: What to say when it's left out, when "Say the <name>" won't do.
    missing: str | None = None


@dataclass(frozen=True)
class Command:
    name: str
    about: str
    args: tuple[Arg, ...]


COMMANDS: tuple[Command, ...] = (
    Command(
        "task",
        "add it to the board for someone to pick up",
        (
            Arg(
                "what",
                "The task, with @owner, !urgent and #tag anywhere in it",
                rest=True,
                missing="Say what it is",
            ),
        ),
    ),
    Command(
        "memory",
        "write something down for the room to keep",
        (
            Arg(
                "key",
                "Where it goes, as folder/name. Leave everything out to open the editor",
                optional=True,
                choices="memory-key",
            ),
            Arg(
                "text",
                "What to write down. Markdown works. Leave it out to finish it in the editor",
                optional=True,
                rest=True,
            ),
        ),
    ),
    Command(
        "thread",
        "start a conversation of its own, with a page to keep what it settles",
        (
            Arg(
                "title",
                "What it's about. It becomes context/<title>, opened on its discussion",
                rest=True,
                missing="Say what it's about",
            ),
        ),
    ),
    Command(
        "agent",
        "start a coding agent on your machine in this room",
        (
            Arg("handle", "What the room calls it, as in @scout", names=True),
            Arg("harness", "Which agent program to start", choices="harness"),
            Arg(
                "folder",
                "Where it works. The machine's first folder if left out",
                optional=True,
                choices="folder",
            ),
            Arg(
                "machine",
                "Which machine. The first one that can start it if left out",
                optional=True,
                choices="machine",
            ),
        ),
    ),
    Command(
        "schedule",
        "wake an agent on a timer. Opens the form to check before it's saved",
        (
            Arg(
                "agent",
                "Which agent it wakes, as in @scout. Leave it out and start with how often "
                "to pick it in the form",
                optional=True,
                choices="agent",
            ),
            Arg(
                "when",
                "How often: 15m, 30m, 1h, 4h, or daily / weekdays followed by a time like "
                "09:00 (UTC)",
                optional=True,
                choices="timing",
            ),
            Arg("prompt", "What to tell it each time it wakes", optional=True, rest=True),
        ),
    ),
    Command(
        "engine",
        "add an engine the hub runs, like the conductor",
        (
            Arg("kind", "What it does", choices="engine"),
            Arg(
                "handle",
                "What the room calls it. Its kind if left out",
                optional=True,
                names=True,
            ),
        ),
    ),
)


def named(name: str) -> Command | None:
    return next((c for c in COMMANDS if c.name == name), None)


def usage(command: Command) -> str:
    """``/agent <handle> <harness> [folder] [machine]``"""
    return " ".join((f"/{command.name}", *(slot(a) for a in command.args)))


def slot(arg: Arg) -> str:
    """One argument as a signature says it: ``<needed>``, ``[optional]``,
    and ``…`` on one that takes the rest of the line."""
    name = f"{arg.name}…" if arg.rest else arg.name
    return f"[{name}]" if arg.optional else f"<{name}>"


@dataclass(frozen=True)
class Span:
    value: str
    start: int
    end: int


@dataclass(frozen=True)
class Parsed:
    command: Command
    #: One per declared argument, in order; None past what was typed.
    args: tuple[Span | None, ...]
    #: The argument the cursor is in, or None on the command's own name or
    #: past the last.
    active: int | None
    #: The word under the cursor (empty in a gap), which a pick replaces.
    word: Span | None

    @property
    def arg(self) -> Arg | None:
        """The argument the cursor is in."""
        return None if self.active is None else self.command.args[self.active]


#: A command's name, as JavaScript's case-blind ``/^\/([a-z0-9._-]+)(?=\s|$)/i``
#: reads it: ASCII letters either case, then any Unicode space or the end.
_HEAD = re.compile(r"/([A-Za-z0-9._-]+)(?=\s|\Z)")
_WORD = re.compile(r"\S+")


def parse(text: str, cursor: int | None = None) -> Parsed | None:
    """The command ``text`` runs, and where ``cursor`` is in it; None for a
    message."""
    cursor = len(text) if cursor is None else cursor
    head = _HEAD.match(text)
    if head is None:
        return None
    command = named(head.group(1).lower())
    if command is None:
        return None
    name_end = head.end()
    words = [
        Span(m.group(), name_end + m.start(), name_end + m.end())
        for m in _WORD.finditer(text[name_end:])
    ]
    rest_at = next((i for i, a in enumerate(command.args) if a.rest), -1)
    args = tuple(
        _rest(text, words[i:]) if i == rest_at else (words[i] if i < len(words) else None)
        for i in range(len(command.args))
    )
    if cursor <= name_end:
        return Parsed(command, args, None, None)
    # The word the cursor touches, or the gap it sits in: then the next word to type.
    index = next((i for i, w in enumerate(words) if w.start <= cursor <= w.end), -1)
    if index >= 0:
        word = words[index]
    else:
        index = sum(1 for w in words if w.end < cursor)
        word = Span("", cursor, cursor)
    at = rest_at if 0 <= rest_at <= index else index
    active = at if at < len(command.args) else None
    return Parsed(command, args, active, None if active is None else word)


def _rest(text: str, taken: list[Span]) -> Span | None:
    if not taken:
        return None
    start, end = taken[0].start, taken[-1].end
    return Span(text[start:end], start, end)


def missing(parsed: Parsed) -> str | None:
    """What stops a command from running: the first argument it needs that
    isn't there."""
    for arg, span in zip(parsed.command.args, parsed.args, strict=True):
        if not arg.optional and not (span and span.value):
            said = arg.missing or f"Say the {arg.name}"
            return f"{said}: {usage(parsed.command)}"
    return None


def value(parsed: Parsed, name: str) -> str:
    """The value typed for the argument ``name``, trimmed, or ``""``."""
    for arg, span in zip(parsed.command.args, parsed.args, strict=True):
        if arg.name == name:
            return span.value.strip() if span else ""
    return ""
