# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""How ``/schedule`` reads its line, and the schedule it saves.

``/schedule @scout daily 09:00 check the board`` reads as: wake @scout, every
day at 09:00 UTC, and tell it "check the board". Every part can be left out
but the agent. The words are read in order rather than by position: a first
word starting with ``@`` is the agent, then a word that's a timing (with a
time after ``daily`` or ``weekdays``), and the rest is what to tell it. A
word that isn't a timing starts the prompt, so nothing is guessed.

In the app it fills in the New Schedule form, since a schedule spends model
turns again and again. The TUI has no form, so it says what it would save and
asks first. What it saves is the form's: every 30 minutes when no timing is
given, checked "always", named for its agent (the app's
``components/schedules/schedule-form.tsx``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from mycelium.tui.state.commands.choices import Choice
from mycelium.tui.state.commands.signatures import Parsed

#: The ``when`` values ``/schedule`` completes.
TIMINGS = (
    Choice("15m", "every 15 minutes"),
    Choice("30m", "every 30 minutes"),
    Choice("1h", "every hour"),
    Choice("4h", "every 4 hours"),
    Choice("daily", "every day, at a time you give next (09:00 if not)"),
    Choice("weekdays", "Monday to Friday, at a time you give next (09:00 if not)"),
)
#: The intervals the form offers as one click; any other is a custom one.
PRESETS = ("15m", "30m", "1h", "4h")
#: The check a new schedule runs before it wakes its agent: none.
CHECK = "always"

_TIME = re.compile(r"([01]?[0-9]|2[0-3]):([0-5][0-9])")
_INTERVAL = re.compile(r"[0-9]+[mh]")


@dataclass(frozen=True)
class Every:
    every: str


@dataclass(frozen=True)
class Daily:
    time: str
    weekdays: bool


@dataclass(frozen=True)
class Custom:
    text: str


type Timing = Every | Daily | Custom

#: When it runs with no timing given.
DEFAULT: Timing = Every("30m")


@dataclass(frozen=True)
class Draft:
    """What a line says: who it wakes, how often, and what to tell it."""

    owner: str | None = None
    timing: Timing | None = None
    prompt: str | None = None


def draft(parsed: Parsed) -> Draft:
    """What ``/schedule``'s line says."""
    words = " ".join(a.value.strip() for a in parsed.args if a and a.value.strip()).split()
    i, owner, timing = 0, None, None
    if i < len(words) and words[i].startswith("@"):
        owner = words[i][1:] or None
        i += 1
    when = words[i].lower() if i < len(words) else ""
    if _INTERVAL.fullmatch(when):
        timing = Every(when) if when in PRESETS else Custom(when)
        i += 1
    elif when in {"daily", "weekdays"}:
        # A time right after the word belongs to it, not to the prompt.
        time = _TIME.fullmatch(words[i + 1]) if i + 1 < len(words) else None
        at = f"{time.group(1).zfill(2)}:{time.group(2)}" if time else "09:00"
        timing = Daily(at, weekdays=when == "weekdays")
        i += 2 if time else 1
    prompt = " ".join(words[i:])
    return Draft(owner, timing, prompt or None)


def sends(timing: Timing) -> dict[str, str]:
    """What a timing sends the hub: an interval, or a cron line (a custom
    one with spaces in it is one)."""
    match timing:
        case Every(every):
            return {"every": every}
        case Daily(time, weekdays):
            hour, minute = time.split(":")
            return {"cron": f"{int(minute)} {int(hour)} * * {'1-5' if weekdays else '*'}"}
        case Custom(text):
            text = text.strip()
            return {"cron": text} if " " in text else {"every": text}


def words(timing: Timing) -> str:
    """A timing as it's said: "every 30m", "every weekday at 09:00 UTC"."""
    match timing:
        case Every(every):
            return f"every {every}"
        case Daily(time, weekdays):
            return f"every {'weekday' if weekdays else 'day'} at {time} UTC"
        case Custom(text):
            text = text.strip()
            if not text:
                return "on a timing you haven't set"
            return f"on the cron line {text} (UTC)" if " " in text else f"every {text}"


def name(owner: str, check: str = CHECK) -> str:
    """A schedule's name from its agent and its check."""
    parts = (_slug(owner), _slug(check.split(":", 1)[0] if check.startswith("search:") else check))
    return "-".join(p for p in parts if p) or "schedule"


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
