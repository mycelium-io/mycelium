# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What's being typed at the cursor that the composer completes, and the
draft with a pick in its place.

- A **mention**: an ``@``, ``@~`` or ``@!`` where a mention counts
  (:data:`mycelium.mentions.MENTION`: at the start, or after whitespace, ``(``
  or ``<``), so the ``@`` in ``ana@example.com`` opens nothing.
- A **memory**: ``[[`` and the key so far, wherever it stands, as the app's.
- A **skill**: a ``/`` at the start or after whitespace, so ``and/or`` and a
  path's slashes open nothing. At the very start it's a command too.
- An **argument** of a command (:mod:`..commands.signatures`) that has values
  to pick from, like ``/engine``'s kind. One that names something new, like
  ``/agent``'s handle, opens nothing, so its ``@`` isn't a mention.

None of them inside code. Each counts its whole word, past the cursor too:
going back into ``@builder`` to put ``~`` after the ``@`` re-picks the whole
handle rather than leaving its end behind. ``[[`` is checked first, since a
memory key can hold a slash.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from mycelium import mentions
from mycelium.tui.state.commands import signatures

type Kind = Literal["mention", "memory", "skill", "arg"]

#: Each kind, right before the cursor: its sigil, then what's typed of it.
_BEFORE: dict[Kind, re.Pattern[str]] = {
    "memory": re.compile(r"\[\[()([^\]\n]*)\Z"),
    "mention": re.compile(r"(?:^|(?<=[\s(<]))@([!~]?)([\w.:-]*)\Z"),
    "skill": re.compile(r"(?:^|(?<=\s))/()([\w.-]*)\Z"),
}
#: What's left of each kind's word after the cursor. A memory's counts only
#: when it's closed, ``]]`` and all.
_AFTER: dict[Kind, re.Pattern[str]] = {
    "memory": re.compile(r"[^\]\n]*\]\]"),
    "mention": re.compile(r"[\w.:-]*"),
    "skill": re.compile(r"[\w.-]*"),
}
#: How each kind opens, before its sigil.
_OPENS: dict[Kind, str] = {"memory": "[[", "mention": "@", "skill": "/"}
#: What, right after a pick, already ends it: no space added.
_ENDS = re.compile(r"[\s.,;:!?)\]]")


@dataclass(frozen=True)
class Typing:
    """What's being typed: its kind, where it stands in the draft (its opening
    and sigil included), its sigil (a mention's ``""``, ``"~"`` or ``"!"``),
    and what's typed of it so far, lowercased."""

    kind: Kind
    start: int
    end: int
    sigil: str
    query: str


@dataclass(frozen=True)
class Offer:
    """One thing the list offers: what picking it puts in the draft, how the
    list says it, and a quieter word about it."""

    id: str
    insert: str
    label: str
    detail: str
    #: Part of a value, like a folder: the cursor stays in the word, so what's
    #: inside it is offered next.
    keep: bool = False


def typing_at(text: str, cursor: int) -> Typing | None:
    """What's being typed at ``cursor`` in ``text`` to complete, if anything."""
    command = signatures.parse(text, cursor)
    if command is not None and command.word is not None and (arg := command.arg) is not None:
        word = command.word
        if arg.choices is not None:
            return Typing("arg", word.start, word.end, "", text[word.start : cursor].lower())
        if arg.names:
            return None
    blanked = mentions.blank_code(text)
    for kind, before in _BEFORE.items():
        found = before.search(blanked, 0, cursor)
        if found is not None:
            return _typing(kind, found, text, blanked, cursor)
    return None


def put(text: str, typing: Typing, offer: Offer) -> tuple[str, int]:
    """``text`` with ``offer`` in place of what's being typed, and where the
    cursor goes: after it and a space, unless a space or punctuation already
    follows it there. A pick that's part of a value (a folder) keeps the
    cursor right after it."""
    after = text[typing.end :]
    if offer.keep:
        return text[: typing.start] + offer.insert + after, typing.start + len(offer.insert)
    insert = offer.insert if _ENDS.match(after) else f"{offer.insert} "
    cursor = typing.start + len(insert) + (1 if after[:1].isspace() else 0)
    return text[: typing.start] + insert + after, cursor


def _typing(kind: Kind, before: re.Match[str], text: str, blanked: str, cursor: int) -> Typing:
    start, sigil = before.start(), before.group(1)
    after = _AFTER[kind].match(blanked, cursor)
    end = after.end() if after else cursor
    # A handle or a skill's name never ends on a dot or a colon: that's the
    # sentence's.
    while kind != "memory" and end > cursor and blanked[end - 1] in ".:":
        end -= 1
    typed = text[start + len(_OPENS[kind]) + len(sigil) : end]
    if kind == "memory" and typed.endswith("]]"):
        typed = typed[:-2]
    return Typing(kind, start, end, sigil, typed.lower())
