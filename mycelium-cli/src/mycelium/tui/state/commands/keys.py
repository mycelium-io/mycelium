# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where ``/memory`` and ``/thread`` write: a key's rules, a thread's key
from its title, and where a key being typed can go (the app's
``lib/memory-location.ts`` and ``memoryKeyChoices``)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from typing import TYPE_CHECKING

from mycelium.tui.state.commands.choices import Choice

if TYPE_CHECKING:
    from collections.abc import Iterable

#: Folders every room has, offered even before anything is written in them.
STANDARD_FOLDERS = ("context", "decisions", "procedures", "status", "skills")
#: Folders a key being typed isn't offered at the top: the room's own.
_KEPT = ("agents/", "log/")
#: A key's longest.
KEY_MOST = 512

_SEGMENT = re.compile(r"[a-z0-9][a-z0-9._-]*")


def slugify(title: str) -> str:
    """A title as a key's last part: ``Refund policy for double charges`` →
    ``refund-policy-for-double-charges``."""
    plain = unicodedata.normalize("NFKD", title.lower())
    plain = re.sub("[̀-ͯ]", "", plain)
    slug = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")
    return slug[:60].rstrip("-")


def thread_key(title: str) -> str | None:
    """Where ``/thread <title>`` puts a conversation: ``context/<slug>``, or
    None when the title has nothing a key can be made from."""
    slug = slugify(title)
    return f"context/{slug}" if slug else None


def key_problem(key: str) -> str | None:
    """Why ``key`` can't be used, or None when it can."""
    if not key:
        return "Give it a name."
    if len(key) > KEY_MOST:
        return "That's too long for a key."
    segments = key.split("/")
    if any(s in {"", ".", ".."} for s in segments):
        return "Folders can't be empty."
    if not all(_SEGMENT.fullmatch(s) for s in segments):
        return "Use lowercase letters, digits, - and _, with / between folders."
    return None


def choices(keys: Iterable[str], typed: str) -> list[Choice]:
    """Where a memory can go, for the word typed so far: the folders under
    it (open, so picking one lists what's inside), busiest first, then the
    memories already there, which a write would replace."""
    cut = typed.rfind("/")
    base = typed[: cut + 1] if cut >= 0 else ""
    folders: Counter[str] = Counter()
    here: list[str] = []
    for key in keys:
        if not key.startswith(base):
            continue
        rest = key[len(base) :]
        slash = rest.find("/")
        if slash < 0:
            here.append(key)
        else:
            folders[base + rest[: slash + 1]] += 1
    if not base:
        for folder in STANDARD_FOLDERS:
            folders.setdefault(f"{folder}/", 0)
    # The app sorts names with localeCompare: for lowercase keys the same
    # order, except that it puts ``_`` before ``-``.
    shown = sorted(
        ((f, n) for f, n in folders.items() if base or f not in _KEPT),
        key=lambda fn: (-fn[1], fn[0]),
    )
    return [
        *(Choice(f, f"folder · {_memories(n)}" if n else "folder", is_open=True) for f, n in shown),
        *(Choice(k, "already here · writing replaces it") for k in sorted(here)),
    ]


def _memories(n: int) -> str:
    return "1 memory" if n == 1 else f"{n} memories"
