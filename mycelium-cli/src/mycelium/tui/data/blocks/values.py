# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""One value of room-written JSON, taken only when it has the shape asked
for; anything else reads as unsaid."""

from __future__ import annotations

from datetime import datetime
from typing import Any


def text(value: Any) -> str | None:  # noqa: ANN401 - room-written JSON
    return value if isinstance(value, str) else None


def count(value: Any) -> int | None:  # noqa: ANN401 - room-written JSON
    # A bool is an int to Python, never a count or an exit code here.
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def items(value: Any) -> list[Any]:  # noqa: ANN401 - room-written JSON
    return value if isinstance(value, list) else []


def obj(value: Any) -> dict[str, Any]:  # noqa: ANN401 - room-written JSON
    return value if isinstance(value, dict) else {}


def handle(value: Any) -> str | None:  # noqa: ANN401 - room-written JSON
    """A handle without its ``@``."""
    return (text(value) or "").removeprefix("@") or None


def time(value: Any) -> datetime | None:  # noqa: ANN401 - room-written JSON
    """An ISO 8601 time with its zone; a time without one isn't trusted to
    say when, so it reads as unsaid."""
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value)
    except ValueError:
        return None
    return at if at.tzinfo is not None else None
