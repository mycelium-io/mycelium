# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a picker lists and how typing narrows it, for every picker the TUI has
(rooms, memories), so each one narrows the same way."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Choice:
    #: What picking it hands back.
    id: str
    label: str
    #: A quieter word after the label: a key, "private", "here".
    detail: str = ""


def narrow(choices: list[Choice], query: str) -> list[Choice]:
    """The choices every word of ``query`` is in (label or detail, any case),
    in the order they came."""
    words = query.lower().split()
    return [c for c in choices if all(w in f"{c.label} {c.detail}".lower() for w in words)]
