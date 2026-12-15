# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Which ``@mentions`` in a draft will ask someone, so the composer can mark
them as they're typed.

A mention is found as the hub finds it (:mod:`mycelium.mentions`): at the
start of the text or after whitespace, ``(`` or ``<``, never inside code. It's
marked only when it names a member of the room, or ``@here`` or ``@all``; a
name that's no one here stays plain, so a typo shows before it's sent. Each is
marked in its own form: plain, silent (``@~``) or urgent (``@!``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from mycelium import mentions

if TYPE_CHECKING:
    from collections.abc import Collection


@dataclass(frozen=True)
class Mark:
    """One mention to mark: its line, where it starts and ends in that line's
    UTF-8 bytes (as the text area counts), and its form."""

    row: int
    start: int
    end: int
    #: ``plain``, ``silent`` or ``urgent`` (:data:`mycelium.mentions.MODES`).
    mode: str


def marks(text: str, members: Collection[str]) -> list[Mark]:
    """Every mention in ``text`` that names one of ``members`` or a group."""
    found = []
    for m in mentions.MENTION.finditer(mentions.blank_code(text)):
        sigil, handle = m.group(1), m.group(2)
        if handle not in members and handle.lower() not in mentions.GROUPS:
            continue
        # A mention never spans lines: a handle holds no whitespace.
        line_start = text.rfind("\n", 0, m.start()) + 1
        row = text.count("\n", 0, m.start())
        before = text[line_start : m.start()].encode()
        token = text[m.start() : m.end()].encode()
        found.append(Mark(row, len(before), len(before) + len(token), mentions.MODES[sigil]))
    return found
