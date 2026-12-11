# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a reference being typed could be (:mod:`.typing` finds it): a memory
for ``[[``, a skill for ``/``, as the app's composer offers them.

A memory is matched anywhere in its key, since keys share their folders
(``work/``, ``decisions/``), and listed as the room lists them, the one
written last first. A skill is matched from the start of its name.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mycelium.tui.state.completion.typing import Offer

if TYPE_CHECKING:
    from collections.abc import Sequence

    from mycelium.tui.state.completion.typing import Typing
    from mycelium.tui.state.memory import Listing, Skill

#: The most a list offers; typing narrows it.
MOST = 6


def memories(typing: Typing, listed: Sequence[Listing]) -> list[Offer]:
    """The memories whose key holds what's typed, each by its key, with its
    title when it has its own."""
    return [
        Offer(m.key, f"[[{m.key}]]", f"[[{m.key}]]", m.title if m.title != m.key else "memory")
        for m in listed
        if typing.query in m.key.lower()
    ][:MOST]


def skills(typing: Typing, listed: Sequence[Skill]) -> list[Offer]:
    """The skills whose name starts with what's typed, saying what each is for."""
    return [
        Offer(s.name, f"/{s.name}", f"/{s.name}", s.description or "skill")
        for s in listed
        if s.name.lower().startswith(typing.query)
    ][:MOST]
