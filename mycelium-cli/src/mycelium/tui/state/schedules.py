# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A room's schedules: each agent's own check-in, kept and fired by the hub
(``app/services/schedules.py``), as the app's Schedules view shows them
(``components/schedules/room-schedules.tsx``)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from mycelium.tui.state.asking import Asking
from mycelium.tui.state.model import Handle, MemoryKey

#: A schedule's state, as its row says it.
STATES = {"active": "active", "paused": "paused", "expired": "expired"}

#: What a run did, as its row says it (the app's ``RESULT_LABEL``).
RESULTS = {
    "woke": "woke the agent",
    "quiet": "nothing to do",
    "held": "already queued",
    "busy": "agent busy",
    "error": "check failed",
}


@dataclass(frozen=True)
class Schedule:
    name: str
    owner: Handle
    #: ``every`` an interval (``30m``), else a ``cron`` line.
    every: str | None
    cron: str | None
    #: The pre-check the hub runs before it wakes the agent.
    check: str
    state: str
    #: What the agent is woken with.
    prompt: str = ""
    task: MemoryKey | None = None
    paused_by: Handle | None = None
    next_run: datetime | None = None
    last_run: datetime | None = None
    last_result: str | None = None

    @property
    def when(self) -> str:
        return f"every {self.every}" if self.every else f"cron {self.cron or ''}".strip()


def until(at: datetime | None, now: datetime) -> str:
    """When the next run is due, as a phrase that reads whole on its own line:
    ``due now``, ``due in 12m``, ``due in 3h``, then the day and time in the
    person's own zone within the week (``due Mon 09:00``), else the date
    (``due Dec 21``). The app's table says the same in a "next" column."""
    if at is None:
        return "not scheduled"
    minutes = int((at - now).total_seconds() // 60)
    if minutes < 1:
        return "due now"
    if minutes < 60:  # noqa: PLR2004
        return f"due in {minutes}m"
    if minutes < 60 * 24:
        return f"due in {minutes // 60}h"
    local = at.astimezone()
    if minutes < 60 * 24 * 7:
        return f"due {local:%a %H:%M}"
    return f"due {local:%b} {local.day}"


class ScheduleAct(Enum):
    RUN = "run"
    PAUSE = "pause"
    RESUME = "resume"
    RENEW = "renew"
    DELETE = "delete"


#: Each act as a choice in a schedule's menu: its label and a quieter word.
ACT_LABELS = {
    ScheduleAct.RUN: ("Run now", "its check first"),
    ScheduleAct.PAUSE: ("Pause", "it stops waking the agent"),
    ScheduleAct.RESUME: ("Resume", "it wakes the agent again"),
    ScheduleAct.RENEW: ("Renew", "pushes back when it expires"),
    ScheduleAct.DELETE: ("Delete…", "asks first"),
}


def acts(s: Schedule) -> tuple[ScheduleAct, ...]:
    """What can be done to ``s``, as the app's row menu offers it: an expired
    one can't be paused or resumed, only run, renewed or deleted."""
    if s.state == "expired":
        return (ScheduleAct.RUN, ScheduleAct.RENEW, ScheduleAct.DELETE)
    pause = ScheduleAct.RESUME if s.state == "paused" else ScheduleAct.PAUSE
    return (ScheduleAct.RUN, pause, ScheduleAct.RENEW, ScheduleAct.DELETE)


def asking(act: ScheduleAct, s: Schedule) -> Asking | None:
    """The question before deleting; the rest are done when chosen."""
    if act is not ScheduleAct.DELETE:
        return None
    return Asking(
        f'Delete the schedule "{s.name}"?',
        f"@{s.owner} stops being woken by it. A new schedule would have to be made to bring it back.",
        "Delete",
    )
