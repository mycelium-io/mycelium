# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What each kind of link looks like in prose, as the app's
``lib/message-links.ts``, ``lib/path-shape.ts`` and ``lib/ref-shape.ts`` write
them. Every pattern is ASCII, as JavaScript's ``\\w`` is.

A pattern only proposes a span. Whether it may link is decided by
:mod:`.find`'s boundary rule and by the room's evidence.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from enum import StrEnum
from urllib.parse import unquote

from mycelium import mentions


class Kind(StrEnum):
    #: ``[[key]]``, ``![[key]]`` or ``[[key|label]]``.
    WIKILINK = "wikilink"
    #: ``myc://key``.
    MYC = "myc"
    #: ``http://``, ``https://`` or ``www.``.
    URL = "url"
    EMAIL = "email"
    #: ``file://``.
    FILE_URL = "file-url"
    #: One of the person's own ``scheme:id`` links, any ``@version`` with it.
    REF = "ref"
    MENTION = "mention"
    #: ``/name``.
    SKILL = "skill"
    #: Eight hex characters that name one of the room's threads.
    THREAD = "thread"
    #: A key the room has, with a slash in it.
    MEMORY_KEY = "memory-key"
    #: Rooted, or ending in a file's extension.
    PATH = "path"


WIKILINK = r"!?\[\[[^\]\n]+\]\]"
MYC = r"myc://[^\s)\]>\"'`]*[^\s)\]>\"'`.,;:!?]"
FILE_URL = r"file://[^\s)\]>\"'`]*[^\s)\]>\"'`.,;:!?]"
URL = r"(?:https?://|www\.)[^\s<>\"'`]+"
EMAIL = r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
#: A person signed in by email has their address as their handle: ``@june@example.com``.
MENTION = rf"@[~!]?{mentions.HANDLE}(?:@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)?"
SKILL = r"/[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?"
THREAD = r"[0-9a-f]{8}"
MEMORY_KEY = r"\w[\w.+-]*(?:/[\w.+-]*\w)+"
#: At least two parts joined by ``/``, standing alone (not inside a URL, a
#: word or a mention), its last character a letter or digit so a sentence's
#: full stop isn't taken with it.
PATH = r"(?<![\w@/:.~\\-])(?:~/|\.{1,2}/|/)?(?:[\w.+-]+/)+[\w.+-]*\w"

_PATH = re.compile(PATH, re.ASCII)
_ROOTED = re.compile(r"(?:~/|\.{1,2}/|/)")
#: A file's extension has a letter in it, so a version's ``.2`` isn't one.
_EXTENSION = re.compile(r"\.(?=[0-9]*[A-Za-z])[A-Za-z0-9]{1,10}\Z")


def is_path(text: str) -> bool:
    """Whether ``text``, whole, is a path a message could mean: rooted (``/``,
    ``~/``, ``./``, ``../``) or ending in a file's extension, so ``and/or``
    and ``1/2`` stay words."""
    return _PATH.fullmatch(text) is not None and (
        _ROOTED.match(text) is not None or _EXTENSION.search(text) is not None
    )


_FILE_URL = re.compile(r"file://(?:localhost)?(/[^?#]*)", re.IGNORECASE)


def file_url_path(url: str) -> str | None:
    """The path a ``file://`` URL names on this computer (``file:///a/b`` or
    ``file://localhost/a/b``), decoded; None for another host."""
    found = _FILE_URL.fullmatch(url)
    if found is None:
        return None
    try:
        return unquote(found.group(1), errors="strict")
    except UnicodeDecodeError:
        return None


def web_address(url: str) -> str:
    """Where a URL goes: one written ``www.`` is an https address."""
    return f"https://{url}" if url.startswith("www.") else url


_URL_END = re.compile(r"[.,;:!?'\"*_~]+\Z")


def trim_url(url: str) -> str:
    """A URL's end, as GFM reads one: trailing punctuation off, and a closing
    bracket only when the URL opened one."""
    out = _URL_END.sub("", url)
    while out.endswith(")") and out.count("(") < out.count(")"):
        out = _URL_END.sub("", out[:-1])
    return out


# A reference's id: letters, digits and ``_``, with ``.``, ``-`` and ``~``
# inside but never at its end, so the full stop after it in a sentence is left
# out. A ``@version`` may follow.
_ID = r"[A-Za-z0-9_](?:[A-Za-z0-9_.~-]*[A-Za-z0-9_])?"
_VERSION = r"@[A-Za-z0-9_](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?"
_SCHEME = re.compile(r"[a-z][a-z0-9-]{0,31}")


def ref(schemes: Iterable[str]) -> str | None:
    """The pattern for the person's own ``scheme:id`` links; None when they
    have none. Longer schemes come first, so one that starts another is never
    matched short. Nothing may come right before the scheme that would make it
    part of a longer word, a path, an address or another token."""
    names = [s for s in schemes if _SCHEME.fullmatch(s)]
    names.sort(key=len, reverse=True)
    if not names:
        return None
    return rf"(?<![\w\-/#.:@~!])(?:{'|'.join(names)}):{_ID}(?:{_VERSION})?(?![\w/@])"
