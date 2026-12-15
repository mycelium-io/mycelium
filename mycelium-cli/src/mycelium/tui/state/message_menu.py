# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What enter on a message offers: what the message points at, in the order
its text names them, then what can be done with the message, as the app's
message bar does it (``components/message-actions.tsx``).

A target is a web link, a ``scheme:id`` reference, a ``[[memory]]``, an
``@mention`` or a thread's short id. Each says the words the message draws
for it (``lit``), so the chat can light them in place while it's chosen.
Code isn't scanned, as the chat links nothing inside it (nor does the app).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from mycelium import mentions
from mycelium.tui.render import tokens
from mycelium.tui.state.links import BARE, MD_LINK, REF, host_of

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


class Points(StrEnum):
    WEB = "web"
    REF = "ref"
    MEMORY = "memory"
    MEMBER = "member"
    THREAD = "thread"


@dataclass(frozen=True)
class Target:
    points: Points
    #: Where it goes: an address, a ``scheme:id``, a memory key, a handle, an episode.
    value: str
    #: What the menu calls it.
    label: str
    #: The words the message draws for it, lit while it's chosen.
    lit: str
    #: What kind of place it is, beside the label.
    detail: str = ""


class Act(StrEnum):
    UNFOLD = "unfold"
    FOLD = "fold"
    THREAD = "thread"
    START_THREAD = "start-thread"
    REPLY = "reply"
    QUOTE = "quote"
    TASK = "task"
    COPY = "copy"
    COPY_SENDER = "copy-sender"
    #: A status line's link (:mod:`.notice_menu`).
    COPY_LINK = "copy-link"


@dataclass(frozen=True)
class Action:
    act: Act
    label: str
    #: The letter that does it without moving to it.
    key: str


#: Fenced code and inline code: set apart from the prose, as markdown does.
_CODE = re.compile(r"```.*?(?:```|$)|`[^`\n]*`", re.DOTALL)


def targets(text: str, threads: Mapping[str, tuple[str, str | None]] | None = None) -> list[Target]:
    """What ``text`` points at, each once, in the order it's named."""
    prose = _CODE.sub(lambda m: " " * len(m.group()), text)
    found: list[tuple[int, int, Target]] = []
    for m in MD_LINK.finditer(prose):
        # The words as the chat draws them: code in a link's words is still
        # its words, without the backticks.
        url, words = m.group(2), text[m.start(1) : m.end(1)].replace("`", "").strip()
        found.append(
            (m.start(), m.end(), Target(Points.WEB, url, words, words, host_of(url) or ""))
        )
    for m in BARE.finditer(prose):
        found.append(
            (
                m.start(),
                m.end(),
                Target(Points.WEB, m.group(), m.group(), m.group(), host_of(m.group()) or ""),
            )
        )
    for m in REF.finditer(prose):
        token = m.group(1)
        found.append((m.start(1), m.end(1), Target(Points.REF, token, token, token, "reference")))
    at = 0
    for span in tokens.spans(prose, threads):
        start, at = at, at + len(span.text)
        target = _token(span)
        if target is not None:
            found.append((start, at, target))
    return _first_each(_without_overlaps(found))


def actions(
    *, folded: bool | None, thread: bool, can_write: bool, in_channel: bool
) -> list[Action]:
    """What can be done with a message: unfold or fold it when it's long
    (``folded`` None when it fits), its thread, and, for someone who can
    write, a reply and a quote, and for a message in the room's channel a
    thread or a task started from it, as the hub starts those only from the
    channel; copying it always."""
    out: list[Action] = []
    if folded is not None:
        out.append(
            Action(Act.UNFOLD, "Show it all", "o") if folded else Action(Act.FOLD, "Fold it", "o")
        )
    if thread:
        out.append(Action(Act.THREAD, "Open the thread", "t"))
    elif can_write and in_channel:
        out.append(Action(Act.START_THREAD, "Start a thread", "t"))
    if can_write:
        out += [Action(Act.REPLY, "Reply", "r"), Action(Act.QUOTE, "Quote", "q")]
    if can_write and in_channel:
        out.append(Action(Act.TASK, "Make a task", "k"))
    out += [Action(Act.COPY, "Copy text", "c"), Action(Act.COPY_SENDER, "Copy @sender", "s")]
    return out


def _token(span: tokens.Span) -> Target | None:
    match span.kind:
        case tokens.Kind.LINK | tokens.Kind.EMBED if span.target:
            shown = span.label or span.target
            lit = shown if span.kind is tokens.Kind.LINK else f"↳ {shown}"
            return Target(Points.MEMORY, span.target, shown, lit, "memory")
        case tokens.Kind.MENTION:
            handle = span.text.lstrip("@").lstrip("".join(mentions.MODES)).lower()
            if handle in mentions.GROUPS:
                return None
            return Target(Points.MEMBER, handle, f"@{handle}", span.text, "member")
        case tokens.Kind.THREAD if span.target:
            return Target(Points.THREAD, span.target, span.label or span.text, span.text, "thread")
    return None


def _without_overlaps(found: Iterable[tuple[int, int, Target]]) -> list[tuple[int, int, Target]]:
    """The first of any that overlap, by where it starts (a markdown link
    before the address inside it)."""
    kept: list[tuple[int, int, Target]] = []
    for start, end, target in sorted(found, key=lambda f: (f[0], -f[1])):
        if kept and start < kept[-1][1]:
            continue
        kept.append((start, end, target))
    return kept


def _first_each(found: list[tuple[int, int, Target]]) -> list[Target]:
    seen: set[tuple[Points, str]] = set()
    out = []
    for _, _, target in found:
        key = (target.points, target.value.lower())
        if key not in seen:
            seen.add(key)
            out.append(target)
    return out
