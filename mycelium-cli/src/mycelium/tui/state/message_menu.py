# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What enter on a message offers: what the message points at, in the order
its text names them, then what can be done with the message, as the app's
message bar does it (``components/message-actions.tsx``).

A target is whatever the message's text links to, found by the one
recognizer the chat draws from (:mod:`.message_links`), and a markdown
link's address. Each says the words the message draws for it (``lit``), so
the chat can light them in place while it's chosen. Code isn't scanned,
except a code span that is exactly one memory key, path or thread id, which
links as the chat draws it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from mycelium import mentions
from mycelium.tui.state.links import MD_LINK, host_of
from mycelium.tui.state.message_links.find import (
    Known,
    Span,
    code_span_link,
    links,
    memory_link,
)
from mycelium.tui.state.message_links.shapes import Kind, file_url_path, web_address

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


class Points(StrEnum):
    WEB = "web"
    REF = "ref"
    MEMORY = "memory"
    MEMBER = "member"
    THREAD = "thread"
    #: An email address: copied, as a terminal can't be sure to open one.
    EMAIL = "email"
    #: A file path: copied, as it may well name a file on another computer.
    PATH = "path"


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


def targets(
    text: str,
    threads: Mapping[str, tuple[str, str | None]] | None = None,
    *,
    memory_keys: frozenset[str] = frozenset(),
    addresses: Mapping[str, str] | None = None,
) -> list[Target]:
    """What ``text`` points at, each once, in the order it's named.

    ``threads`` maps a thread's short id to its episode and title,
    ``memory_keys`` is the room's, and ``addresses`` the person's ``[links]``:
    what the room knows, for the links that need evidence."""
    threads = threads or {}
    known = Known(memory_keys, threads, addresses or {})
    found: list[tuple[int, int, Target]] = []
    for m in _CODE.finditer(text):
        # A fence's text starts with backticks, so it's never one link.
        span = code_span_link(m.group()[1:-1], known)
        if span is not None and (target := _target(span, threads)) is not None:
            found.append((m.start(), m.end(), target))
    prose = _CODE.sub(lambda m: " " * len(m.group()), text)
    for m in MD_LINK.finditer(prose):
        # The words as the chat draws them: code in a link's words is still
        # its words, without the backticks.
        url, words = m.group(2), text[m.start(1) : m.end(1)].replace("`", "").strip()
        found.append(
            (m.start(), m.end(), Target(Points.WEB, url, words, words, host_of(url) or ""))
        )
    found += [
        (span.start, span.end, target)
        for span in links(prose, known)
        if (target := _target(span, threads)) is not None
    ]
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


def _target(  # noqa: PLR0911 - one case per kind of link
    span: Span, threads: Mapping[str, tuple[str, str | None]]
) -> Target | None:
    said = span.text
    match span.kind:
        case Kind.WIKILINK | Kind.MYC:
            link = memory_link(span)
            if link is None:
                return None
            shown = link.label or link.key
            lit = f"↳ {shown}" if link.embed else shown
            return Target(Points.MEMORY, link.key, shown, lit, "memory")
        case Kind.MEMORY_KEY:
            return Target(Points.MEMORY, said, said, said, "memory")
        case Kind.SKILL:
            return Target(Points.MEMORY, f"skills/{said[1:]}", said, said, "skill")
        case Kind.MENTION:
            handle = said.lstrip("@").lstrip("".join(mentions.MODES)).lower()
            if handle in mentions.GROUPS:
                return None
            return Target(Points.MEMBER, handle, f"@{handle}", said, "member")
        case Kind.THREAD:
            episode, title = threads[said]
            return Target(Points.THREAD, episode, title or said, said, "thread")
        case Kind.URL:
            url = web_address(said)
            return Target(Points.WEB, url, said, said, host_of(url) or "")
        case Kind.REF:
            return Target(Points.REF, said, said, said, "reference")
        case Kind.EMAIL:
            return Target(Points.EMAIL, said, said, said, "copy the address")
        case Kind.PATH:
            return Target(Points.PATH, said, said, said, "copy the path")
        case Kind.FILE_URL:
            path = file_url_path(said)
            return Target(Points.PATH, path, said, said, "copy the path") if path else None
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
