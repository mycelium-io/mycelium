# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Finding a message's links, by one rule for every kind.

A span never starts or ends inside a word. It starts at the text's start, or
after whitespace, an opening bracket or a quote; a mention only after
whitespace, ``(`` or ``<``, as the hub reads one. It can't end right before a
letter, digit or underscore, or before a mark that joins words into one
(``./:@#~-`` or a backslash), unless that mark ends the text or no word
follows it (a full stop, then a space).

When two kinds could claim the same text, the first tier wins:

1. explicit syntax: ``[[key]]``, ``![[key]]``, ``myc://``, URLs, emails,
   ``file://``, and the person's own ``scheme:id`` references;
2. a mention, ``@name``, ``@~name`` or ``@!name``;
3. a ``/skill``, and a thread id the room has;
4. inferred with evidence: a memory key the room has, then a path that's
   rooted or ends in a file's extension.

Anything else is prose: ``orb/bead``, ``and/or``, ``1/2``, ``v3.2.2``.

Code is left alone, with one exception (:func:`code_span_link`): a code span
that is exactly one memory key, path or thread id links whole, the way agents
quote a key.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import dataclass, field

from mycelium.tui.state.message_links import shapes
from mycelium.tui.state.message_links.shapes import Kind


@dataclass(frozen=True)
class Span:
    kind: Kind
    start: int
    end: int
    #: The span's text, as written.
    text: str


@dataclass(frozen=True)
class Known:
    """What the room knows, for the kinds that need evidence."""

    #: The room's memory keys.
    memory_keys: Container[str] = frozenset()
    #: The room's threads, by short id.
    threads: Container[str] = frozenset()
    #: The person's own ``scheme:id`` link addresses, by scheme.
    links: Mapping[str, str] = field(default_factory=dict)


_WORD = re.compile(r"\w")
#: Marks that join words into one token: a span never ends against one.
_JOIN = frozenset("./:@#~\\-")
#: JavaScript's ``\s``, written out: the shapes are ASCII, as JavaScript's
#: ``\w`` is, but its whitespace isn't.
_SPACE = "\t\n\v\f\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
#: What may come just before a span: whitespace, an opening bracket or a quote.
_OPENS = f"[{_SPACE}(\\[{{<\"'“‘]"
#: Before a mention, only what the hub takes (``contracts/mentions.json``).
_OPENS_MENTION = f"[{_SPACE}(<]"


@dataclass(frozen=True)
class _Shape:
    kind: Kind
    tier: int
    pattern: re.Pattern[str]
    #: Trims a match to its real end.
    trim: Callable[[str], str] | None = None
    #: Whether the room's evidence lets this match link.
    valid: Callable[[str, Known], bool] | None = None


def _shape(
    kind: Kind,
    tier: int,
    source: str,
    *,
    trim: Callable[[str], str] | None = None,
    valid: Callable[[str, Known], bool] | None = None,
) -> _Shape:
    # Each pattern starts where a span may start, so the engine tries a match
    # only there, and a long unbroken word (a pasted hash) is read once rather
    # than once from every letter.
    opens = _OPENS_MENTION if kind is Kind.MENTION else _OPENS
    starts = f"(?:^|(?<={opens}))"
    return _Shape(kind, tier, re.compile(starts + source, re.ASCII), trim, valid)


_SHAPES = (
    _shape(Kind.WIKILINK, 0, shapes.WIKILINK),
    _shape(Kind.MYC, 0, shapes.MYC),
    _shape(Kind.FILE_URL, 0, shapes.FILE_URL),
    _shape(Kind.URL, 0, shapes.URL, trim=shapes.trim_url),
    _shape(Kind.EMAIL, 0, shapes.EMAIL),
    _shape(Kind.MENTION, 1, shapes.MENTION),
    _shape(Kind.SKILL, 2, shapes.SKILL),
    _shape(Kind.THREAD, 2, shapes.THREAD, valid=lambda t, known: t in known.threads),
    _shape(Kind.MEMORY_KEY, 3, shapes.MEMORY_KEY, valid=lambda t, known: t in known.memory_keys),
    _shape(Kind.PATH, 4, shapes.PATH, valid=lambda t, _: shapes.is_path(t)),
)
_TIERS = sorted({s.tier for s in _SHAPES})


def links(text: str, known: Known | None = None) -> list[Span]:
    """The spans in ``text`` that link somewhere, in order, never overlapping."""
    known = known or Known()
    found = _shapes_for(known)
    taken: list[Span] = []
    for tier in _TIERS:
        for shape in (s for s in found if s.tier == tier):
            taken += [
                span
                for span in _candidates(text, shape, known)
                if not any(span.start < t.end and t.start < span.end for t in taken)
            ]
    return sorted(taken, key=lambda s: s.start)


def code_span_link(text: str, known: Known | None = None) -> Span | None:
    """The one link a code span is, when the whole span is exactly a memory
    key, a path or a thread id; None for any other code."""
    match links(text, known):
        case [only] if only.start == 0 and only.end == len(text) and only.kind in _IN_CODE:
            return only
    return None


_IN_CODE = frozenset({Kind.MEMORY_KEY, Kind.PATH, Kind.THREAD})


#: An agent skill's directive, ``[[mycelium: stance=accept]]``: a word, a
#: colon, then whitespace. Memory keys never hold ``": "``, so it's never a link.
DIRECTIVE = re.compile(r"[A-Za-z][\w-]*:\s")


@dataclass(frozen=True)
class MemoryLink:
    key: str
    #: A ``[[key|label]]``'s own words.
    label: str | None = None
    #: ``![[key]]``: the memory drawn in place, in the app.
    embed: bool = False


def memory_link(span: Span) -> MemoryLink | None:
    """The memory a ``[[key]]``, ``![[key]]``, ``[[key|label]]`` or
    ``myc://key`` names, any ``#anchor`` left off; None for a directive or an
    empty one, which name no memory."""
    inner = _inner(span)
    if inner is None or is_directive(span):
        return None
    key, pipe, label = inner.partition("|")
    key = key.split("#")[0].strip()
    embed = span.text.startswith("!")
    return MemoryLink(key, (label.strip() or None) if pipe else None, embed) if key else None


def is_directive(span: Span) -> bool:
    """Whether a ``[[ ]]`` is the agent skill's directive, which the chat hides."""
    inner = _inner(span) if span.kind is Kind.WIKILINK else None
    return inner is not None and DIRECTIVE.match(inner.strip()) is not None


def _inner(span: Span) -> str | None:
    match span.kind:
        case Kind.MYC:
            return span.text.removeprefix("myc://")
        case Kind.WIKILINK:
            return span.text[3 if span.text.startswith("!") else 2 : -2]
    return None


def _shapes_for(known: Known) -> Iterable[_Shape]:
    """The shapes this room can find, the person's references among the explicit ones."""
    own = shapes.ref(known.links)
    return (_shape(Kind.REF, 0, own), *_SHAPES) if own else _SHAPES


def _candidates(text: str, shape: _Shape, known: Known) -> Iterable[Span]:
    """Every span of one kind that is clean at both ends and has its evidence."""
    at = 0
    while (found := shape.pattern.search(text, at)) is not None:
        start = found.start()
        said = shape.trim(found.group()) if shape.trim else found.group()
        end = start + len(said)
        if said and _ends_clean(text, end) and (shape.valid is None or shape.valid(said, known)):
            yield Span(shape.kind, start, end, said)
            at = end
        else:
            # A match that can't link may hide one that starts inside it.
            at = start + 1


def _ends_clean(text: str, j: int) -> bool:
    if j >= len(text):
        return True
    after = text[j]
    if _WORD.match(after):
        return False
    # A joining mark ends a span only when no word follows it: ``x.html.``
    # ends a sentence, ``x.html.bak`` is a longer name.
    if after in _JOIN:
        return j + 1 >= len(text) or not _WORD.match(text[j + 1])
    return True
