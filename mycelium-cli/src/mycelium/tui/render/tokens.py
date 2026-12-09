# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's own tokens inside a message's prose, found the way the app finds them.

The app's markdown (`components/markdown-content.tsx`, ``TOKENS``) picks out,
in this order: ``![[memory]]`` embeds and ``[[memory]]`` links, mentions in
their three forms (:mod:`mycelium.mentions`), ``/skill`` references after
whitespace, and a thread's eight-hex short id standing alone. This module
splits text into those spans and plain text between them; drawing them is
:mod:`.markdown`'s. Code never reaches here: markdown has already set it apart.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum

from mycelium import mentions

#: An agent skill's directive, ``[[mycelium: stance=accept]]``: a word, a colon,
#: then whitespace. Memory keys never hold ``": "``, so it's never a link.
DIRECTIVE = re.compile(r"^[A-Za-z][\w-]*:\s")

_TOKENS = re.compile(
    r"(?P<link>!?\[\[[^\]\n]+\]\])"
    rf"|(?P<mention>{mentions.MENTION.pattern})"
    r"|(?:(?<=^)|(?<=\s))(?P<skill>/[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?)"
    r"|(?<![\w\-/#.:@])(?P<thread>[0-9a-f]{8})(?![\w\-/])"
)


class Kind(StrEnum):
    TEXT = "text"
    #: ``[[key]]`` or ``[[key|label]]``.
    LINK = "link"
    #: ``![[key]]``: the memory drawn in place, in the app.
    EMBED = "embed"
    MENTION = "mention"
    SKILL = "skill"
    THREAD = "thread"


@dataclass(frozen=True)
class Span:
    kind: Kind
    #: The text as written.
    text: str
    #: A link's or embed's memory key; a thread id's episode, when the room has it.
    target: str | None = None
    #: A link's own label, a mention's mode (``plain``, ``silent``, ``urgent``),
    #: a thread's title.
    label: str | None = None


def spans(text: str, threads: Mapping[str, tuple[str, str | None]] | None = None) -> Iterator[Span]:
    """``text`` as spans, in order, every character in exactly one.

    ``threads`` maps a thread's short id to its episode and title, so a short
    id that names one of the room's threads says which. A directive is left
    out: the chat hides it, as the app does.
    """
    at = 0
    for found in _TOKENS.finditer(text):
        if found.start() > at:
            yield Span(Kind.TEXT, text[at : found.start()])
        at = found.end()
        token = found.group()
        if found.group("link"):
            link = _link(token)
            if link is not None:
                yield link
        elif found.group("mention"):
            sigil = token[1] if token[1:2] in mentions.MODES else ""
            yield Span(Kind.MENTION, token, label=mentions.MODES[sigil])
        elif found.group("skill"):
            yield Span(Kind.SKILL, token)
        else:
            episode, title = (threads or {}).get(token, (None, None))
            yield Span(Kind.THREAD, token, episode, title)
    if at < len(text):
        yield Span(Kind.TEXT, text[at:])


def short_id(episode: str) -> str | None:
    """A thread's short id, the last part of its episode (``threadShortId``)."""
    tail = episode.rsplit(":", 1)[-1]
    return tail if tail and tail != "live" else None


def _link(token: str) -> Span | None:
    embed = token.startswith("!")
    inner = (token[3:-2] if embed else token[2:-2]).strip()
    if not inner or DIRECTIVE.match(inner):
        return None
    target, _, label = inner.partition("|")
    return Span(Kind.EMBED if embed else Kind.LINK, token, target.strip(), label.strip() or None)
