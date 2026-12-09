# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""How long ago something moved, as the peeks say it."""

from __future__ import annotations

from datetime import datetime


def ago(at: datetime | None, now: datetime) -> str:
    """How long ago, in the fewest characters: ``now``, ``5m``, ``3h``, ``2d``."""
    if at is None:
        return ""
    seconds = max(0, int((now - at).total_seconds()))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return f"{seconds // size}{unit}"
    return "now"
