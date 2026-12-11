# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The composer's rules: how tall it grows and what its hairlines say."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

#: The fewest and the most lines the composer grows to.
MIN_LINES, MAX_LINES = 3, 10
#: Rows the window keeps for everything but the chat and the composer.
CHROME_ROWS = 6


def cap(height: int) -> int:
    """How many lines the composer shows before it scrolls inside itself: a
    third of the window, at most 10 and at least 3, so the chat always keeps
    two thirds of the screen."""
    return max(MIN_LINES, min(MAX_LINES, (height - CHROME_ROWS) // 3))


@dataclass(frozen=True)
class Rules:
    """What the composer's top and bottom hairlines say."""

    top: str
    bottom: str


def rules(lines: int, hidden_above: int, *, capped: bool) -> Rules:
    """``lines`` in the draft, ``hidden_above`` scrolled out of sight."""
    top = f"↑ {hidden_above} more above" if hidden_above > 0 else ""
    said = [f"{lines} lines"] if lines > 1 else []
    if capped:
        said.append("ctrl+x e opens it in $EDITOR")
    said.append("?")
    return Rules(top, " · ".join(said))


#: What ``ctrl+x e`` says when there's no editor to open.
NO_EDITOR = "ctrl+x e writes the draft in your editor: set $EDITOR to use it."


def editor(env: Mapping[str, str], installed: Callable[[str], bool]) -> str | None:
    """The editor ``ctrl+x e`` opens: ``$VISUAL``, then ``$EDITOR``, then nano
    when it's installed. None when there's none of them: a person who never
    chose one isn't dropped into vi, which they may not know how to leave."""
    for name in ("VISUAL", "EDITOR"):
        chosen = env.get(name, "").strip()
        if chosen:
            return chosen
    return "nano" if installed("nano") else None
