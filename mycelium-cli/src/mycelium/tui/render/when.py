# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""How long ago something moved, as the peeks say it."""

from __future__ import annotations

from datetime import date, datetime


def ago(at: datetime | None, now: datetime) -> str:
    """How long ago, in the fewest characters: ``now``, ``5m``, ``3h``, ``2d``."""
    if at is None:
        return ""
    seconds = max(0, int((now - at).total_seconds()))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return f"{seconds // size}{unit}"
    return "now"


def day_label(day: date, now: datetime) -> str:
    """``Today``, ``Yesterday``, or the weekday and date, with the year when
    it isn't this one's."""
    here = now.astimezone().date()
    if day == here:
        return "Today"
    if (here - day).days == 1:
        return "Yesterday"
    said = f"{day:%A}, {day:%b} {day.day}"
    return said if day.year == here.year else f"{said}, {day.year}"
