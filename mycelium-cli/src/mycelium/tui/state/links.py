# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a room's messages pointed at outside Mycelium: the app's Links view
(``lib/room-links.ts``) as values.

Two lists, read from message search (``has:link`` and ``has:ref``); nothing
is stored for them. Web links are each http(s) address a message posted, one
row per message and address, newest first. References are each ``scheme:id``
the room named, one row per reference (any ``@version`` folded in), as the
room last wrote it, with how many messages named it.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace
from urllib.parse import quote, urlsplit

from mycelium.tui.state.found import Said

#: The hub's ``message_search._REF``, so a reference here is one search
#: answers ``ref:`` for. Nothing that would make it part of a longer word,
#: path or address may come right before or after it.
REF = re.compile(
    r"(?<![\w:/.@-])([A-Za-z][\w-]*:[A-Za-z0-9](?:[\w./-]*[A-Za-z0-9])?(?:@[\w.-]*[A-Za-z0-9])?)(?![\w:/@-])"
)
#: A markdown link's text and address.
MD_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
#: A bare address, stopped before punctuation that ends its sentence.
BARE = re.compile(r"https?://[^\s<>()\[\]`\"']+[^\s<>()\[\]`\"'.,;:!?]")


@dataclass(frozen=True)
class WebLink:
    said: Said
    url: str
    host: str
    #: The text a markdown link gave it; None for a bare address.
    title: str | None = None


@dataclass(frozen=True)
class Reference:
    #: Where the room last named it.
    said: Said
    scheme: str
    #: ``scheme:id`` without a version: what the row stands for.
    base: str
    #: As the room last wrote it, ``@version`` included.
    latest: str
    #: How many messages named it, any version.
    messages: int = 1


@dataclass(frozen=True)
class Links:
    web: tuple[WebLink, ...] = ()
    refs: tuple[Reference, ...] = ()


def references_in(text: str) -> list[str]:
    """The ``scheme:id[@version]`` references ``text`` names, first seen first."""
    return list(dict.fromkeys(m.group(1) for m in REF.finditer(text or "")))


def addresses_in(text: str) -> list[tuple[str, str | None]]:
    """Each http(s) address in ``text`` once, with the text a markdown link gave it."""
    out: dict[str, str | None] = {}
    for m in MD_LINK.finditer(text or ""):
        title = m.group(1).strip()
        out[m.group(2)] = title if title and title != m.group(2) else None
    for m in BARE.finditer(MD_LINK.sub(" ", text or "")):
        out.setdefault(m.group(0), None)
    return list(out.items())


#: The only schemes a web link opens with: what the chat finds in text, and
#: what the hub puts on a notice. Anything else (``file:``, ``javascript:``)
#: never reaches the browser, whatever put it there.
WEB_SCHEMES = frozenset({"http", "https"})


def is_web(url: str) -> bool:
    """Whether ``url`` is an http or https address, safe to hand the browser."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    return parts.scheme.lower() in WEB_SCHEMES and bool(parts.netloc)


def host_of(url: str) -> str | None:
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    return host.removeprefix("www.") if host else None


def web_links(found: list[Said]) -> tuple[WebLink, ...]:
    """One row per message and address, newest first."""
    out = [
        WebLink(said, url, host, title)
        for said in found
        for url, title in addresses_in(said.text)
        if (host := host_of(url))
    ]
    return tuple(sorted(out, key=lambda w: w.said.at, reverse=True))


def references(found: list[Said]) -> tuple[Reference, ...]:
    """One row per reference, newest first: who named it last, where, and how often."""
    rows: dict[str, Reference] = {}
    for said in sorted(found, key=lambda s: s.at, reverse=True):
        seen: set[str] = set()
        for ref in references_in(said.text):
            base = ref.split("@")[0]
            key = base.lower()
            if key in seen:
                continue
            seen.add(key)
            row = rows.get(key)
            if row is None:
                rows[key] = Reference(said, base[: base.index(":")], base, ref)
            else:
                rows[key] = replace(row, messages=row.messages + 1)
    return tuple(rows.values())


def by_scheme(refs: tuple[Reference, ...]) -> list[tuple[str, list[Reference]]]:
    """References grouped by scheme, the scheme named most recently first."""
    out: dict[str, list[Reference]] = {}
    for ref in refs:
        out.setdefault(ref.scheme, []).append(ref)
    return list(out.items())


def href(addresses: Mapping[str, str], token: str) -> str | None:
    """Where a reference opens, by the person's own ``[links]``: the address
    for its scheme with the whole id, any ``@version`` included, URL-encoded
    into ``{id}``. None for a scheme with no entry, or an address that isn't
    http or https (the app's ``linkHref``)."""
    scheme, colon, rest = token.partition(":")
    address = addresses.get(scheme) if colon and scheme else None
    if not address:
        return None
    # As JavaScript's encodeURIComponent, which the app uses.
    url = address.replace("{id}", quote(rest, safe="-_.!~*'()"))
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    return url if parts.scheme in ("http", "https") and parts.netloc else None
