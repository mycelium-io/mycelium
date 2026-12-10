# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The mention being typed in the draft, who it could be, and the draft with
one picked: what ``@`` completion in the composer works from, as the app's
composer does it (``room-chat-box.tsx``).

A mention is being typed where an ``@``, ``@~`` or ``@!`` stands where a
mention counts (:data:`mycelium.mentions.MENTION`: at the start, or after
whitespace, ``(`` or ``<``, never inside code), with the cursor in the word
after it. So the ``@`` in ``ana@example.com`` or in a code span opens nothing.
The word counts whole, past the cursor too: going back to put ``~`` after an
``@`` re-picks the whole handle rather than leaving its end behind.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from mycelium import mentions
from mycelium.tui.state.agents import same
from mycelium.tui.state.model import MemberKind

if TYPE_CHECKING:
    from collections.abc import Mapping

    from mycelium.tui.state.model import Handle, Member

#: The most members a list offers; typing narrows it.
MOST = 8

#: The sigil, and the handle typed so far, right before the cursor.
_BEFORE = re.compile(r"(?:^|(?<=[\s(<]))@([!~]?)([\w.:-]*)\Z")
#: What's left of the handle after the cursor.
_AFTER = re.compile(r"[\w.:-]*")
#: What, right after a picked handle, already ends it: no space added.
_ENDS = re.compile(r"[\s.,;:!?)\]]")


@dataclass(frozen=True)
class Typing:
    """A mention being typed: where it stands in the draft (its sigil
    included), its sigil (``""``, ``"~"`` or ``"!"``) and its handle so far."""

    start: int
    end: int
    sigil: str
    query: str


@dataclass(frozen=True)
class Reach:
    """How many ``@here`` and ``@all`` wake for this person writing here, as
    the hub resolves them; ``in_task`` when here is a task's thread, where
    ``@here`` is the people taking part."""

    here: int
    all: int
    in_task: bool


@dataclass(frozen=True)
class Offer:
    """One handle the list offers: what picking it puts in the draft, and a
    quieter word on who it is."""

    handle: str
    insert: str
    detail: str


def typing_at(text: str, cursor: int) -> Typing | None:
    """The mention being typed at ``cursor`` in ``text``, if one is."""
    blanked = mentions.blank_code(text)
    before = _BEFORE.search(blanked, 0, cursor)
    if before is None:
        return None
    after = _AFTER.match(blanked, cursor)
    end = after.end() if after else cursor
    # A handle never ends on a dot or a colon: that's the sentence's.
    while end > cursor and blanked[end - 1] in ".:":
        end -= 1
    sigil = before.group(1)
    return Typing(before.start(), end, sigil, text[before.start() + 1 + len(sigil) : end].lower())


def rank(query: str, handle: str) -> int | None:
    """How well ``handle`` matches ``query``, best 0; None for no match. A
    handle that starts with it, then one holding it, then one with its letters
    in order (``bdr`` for ``builder``), as the app's ``mentionRank``."""
    q, h = query.lower(), handle.lower()
    if h.startswith(q):
        return 0
    if q in h:
        return 1
    letters = iter(h)
    return 2 if all(c in letters for c in q) else None


def offered(
    typing: Typing,
    members: Mapping[Handle, Member],
    you: Handle | None,
    *,
    in_task: bool = False,
    reach: Reach | None = None,
) -> list[Offer]:
    """Who the mention being typed could be: the room's members but you, best
    match first, then people before agents before engines, then by handle;
    after them ``@here`` and ``@all`` for what they start with, so reaching
    many is never what a quick pick lands on. Each keeps the sigil typed.

    A group says its reach, as the app's does, since it wakes many at once:
    how many (once ``reach`` is read) and where, ``@here`` in a task's thread
    being the people taking part in it."""
    order = {MemberKind.PERSON: 0, MemberKind.AGENT: 1, MemberKind.ENGINE: 2}
    ranked = sorted(
        (
            (score, order.get(m.kind, 3), m.handle, m)
            for m in members.values()
            if not same(m.handle, you) and (score := rank(typing.query, m.handle)) is not None
        ),
        key=lambda found: found[:3],
    )
    people = [Offer(m.handle, f"@{typing.sigil}{m.handle}", _who(m)) for *_, m in ranked[:MOST]]
    groups = [
        Offer(g, f"@{typing.sigil}{g}", f"group · {_reach(g, in_task=in_task, reach=reach)}")
        for g in sorted(mentions.GROUPS, key=["here", "all"].index)
        if g.startswith(typing.query)
    ]
    return people + groups


def _reach(group: str, *, in_task: bool, reach: Reach | None) -> str:
    where = "in this task" if group == "here" and in_task else "in the room"
    if reach is None:
        return where
    return f"{reach.here if group == 'here' else reach.all} {where}"


def put(text: str, typing: Typing, offer: Offer) -> tuple[str, int]:
    """``text`` with ``offer`` in place of the mention being typed, and where
    the cursor goes: after it and a space, unless a space or punctuation
    already follows it there."""
    after = text[typing.end :]
    insert = offer.insert if _ENDS.match(after) else f"{offer.insert} "
    cursor = typing.start + len(insert) + (1 if after[:1].isspace() else 0)
    return text[: typing.start] + insert + after, cursor


def _who(member: Member) -> str:
    if member.kind is MemberKind.AGENT and member.owner:
        return f"agent · @{member.owner}'s"
    return "person" if member.kind is MemberKind.PERSON else str(member.kind)
