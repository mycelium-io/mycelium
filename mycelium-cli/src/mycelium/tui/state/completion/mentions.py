# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Who a mention being typed could be (:mod:`.typing` finds it): the room's
members, best match first, then ``@here`` and ``@all`` saying how many they
reach, as the app's composer offers them.

The key that picks one picks its form too (:func:`in_form`): enter or tab a
mention, shift+enter one that interrupts, ctrl+enter a silent one, whatever
was typed after the ``@``. A group takes each form as a member does."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from mycelium import mentions
from mycelium.tui.state.agents import same
from mycelium.tui.state.completion.typing import Offer
from mycelium.tui.state.model import MemberKind

if TYPE_CHECKING:
    from collections.abc import Mapping

    from mycelium.tui.state.completion.typing import Typing
    from mycelium.tui.state.model import Handle, Member

#: The most members a list offers; typing narrows it.
MOST = 8

#: A mention's forms, as ``contracts/mentions.json`` names them.
type Form = Literal["mention", "silent", "interrupt"]
#: What follows the ``@`` in each form (``mentions.json``'s ``sigils``).
FORM_MARKS: dict[Form, str] = {"mention": "", "silent": "~", "interrupt": "!"}


def in_form(offer: Offer, form: Form) -> Offer:
    """``offer``, a member or a group, to be put in as a mention of ``form``."""
    return replace(offer, insert=f"@{FORM_MARKS[form]}{offer.id}")


@dataclass(frozen=True)
class Reach:
    """How many ``@here`` and ``@all`` wake for this person writing here, as
    the hub resolves them; ``in_task`` when here is a task's thread, where
    ``@here`` is the people taking part."""

    here: int
    all: int
    in_task: bool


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
    people = [
        Offer(m.handle, f"@{typing.sigil}{m.handle}", f"@{m.handle}", who(m))
        for *_, m in ranked[:MOST]
    ]
    groups = [
        Offer(
            g, f"@{typing.sigil}{g}", f"@{g}", f"group · {_reach(g, in_task=in_task, reach=reach)}"
        )
        for g in sorted(mentions.GROUPS, key=["here", "all"].index)
        if g.startswith(typing.query)
    ]
    return people + groups


def _reach(group: str, *, in_task: bool, reach: Reach | None) -> str:
    where = "in this task" if group == "here" and in_task else "in the room"
    if reach is None:
        return where
    return f"{reach.here if group == 'here' else reach.all} {where}"


def who(member: Member) -> str:
    if member.kind is MemberKind.AGENT and member.owner:
        return f"agent · @{member.owner}'s"
    return "person" if member.kind is MemberKind.PERSON else str(member.kind)
