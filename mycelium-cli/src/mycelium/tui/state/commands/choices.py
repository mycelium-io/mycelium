# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A value an argument can take, and which of them match what's typed:
starts-with first, then contains (the app's ``matchChoices``). Where each
argument's values come from is :mod:`.offers`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass(frozen=True)
class Choice:
    value: str
    about: str = ""
    #: Part of a value, like a folder: picking it keeps the cursor in the word.
    is_open: bool = False


def match(choices: Sequence[Choice], typed: str) -> list[Choice]:
    """``choices`` matching ``typed``: those starting with it, then those
    holding it, each in their order."""
    q = typed.lower()
    if not q:
        return list(choices)
    starts = [c for c in choices if c.value.lower().startswith(q)]
    holds = [c for c in choices if not c.value.lower().startswith(q) and q in c.value.lower()]
    return starts + holds
