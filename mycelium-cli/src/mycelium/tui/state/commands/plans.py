# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a command line does, worked out before anything is sent: a plan
for :mod:`...data.commands` to carry out, or the line that says why it
can't run, in the app's words (``room-chat-box.tsx``'s ``submit`` and
``startAgent``).

A plan that spends model turns again and again (a schedule) or starts a
program on a machine (an agent) asks first (:func:`asking`): the app opens
its form for a schedule, and the TUI, with no form, says what would be saved.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from mycelium.tui.state.asking import Asking
from mycelium.tui.state.commands import capture, keys, machines, schedule
from mycelium.tui.state.commands.offers import ENGINES
from mycelium.tui.state.commands.signatures import Parsed, missing, parse, usage, value


@dataclass(frozen=True)
class FileTask:
    #: What the tasks route is sent, and the fields written onto the task after.
    request: dict[str, str]
    extra: dict[str, Any]


@dataclass(frozen=True)
class WriteMemory:
    """``text`` written at ``key``. ``seen`` is the version the person was
    shown, so the hub refuses the write (409) if it changed since: the one
    ``/``'s list showed, or the one the editor opened on (0 for a page that
    wasn't there). None writes without that check, as the app does for a key
    its list doesn't hold."""

    key: str
    text: str
    seen: int | None = None


@dataclass(frozen=True)
class EditMemory:
    """``/memory <key>`` with nothing to write yet: the person's editor opens
    on the page as it is (:class:`Shown`), and what they leave becomes a
    :class:`WriteMemory` of the version they saw."""

    key: str


@dataclass(frozen=True)
class Shown:
    """A page as the editor opens on it: its text, and its version (0 for
    one not there yet)."""

    text: str
    version: int


@dataclass(frozen=True)
class StartThread:
    """A conversation of its own: a ``context/`` page, made if it isn't there
    yet, and opened."""

    key: str
    title: str


@dataclass(frozen=True)
class StartAgent:
    runner: machines.Runner
    handle: str
    program: machines.Program
    #: Where it works, as the machine checks it; None for its first folder.
    cwd: str | None


@dataclass(frozen=True)
class SaveSchedule:
    #: What the schedules route is sent.
    fields: dict[str, Any]
    owner: str
    timing: schedule.Timing
    prompt: str


@dataclass(frozen=True)
class AddEngine:
    handle: str
    kind: str


#: What goes to the hub as it is.
type Runnable = FileTask | WriteMemory | StartThread | StartAgent | SaveSchedule | AddEngine
#: What a line does: a :class:`Runnable`, or an edit that becomes one.
type Plan = Runnable | EditMemory


@dataclass(frozen=True)
class Refused:
    """Why a line can't run: said on the problem line, and the draft stays."""

    said: str


@dataclass(frozen=True)
class Ran:
    """A plan carried out: what's said of it, and a memory to open (the page
    ``/thread`` started)."""

    said: str
    opens: str | None = None


#: What a reader with no handle is told.
READ_ONLY = "read-only, start it with --as <handle> to write"


def plan(  # noqa: PLR0911 - one way out per command
    text: str, actor: str | None, runners: list[machines.Runner] | None = None
) -> Plan | Refused | None:
    """What ``text`` does when sent by ``actor``: None for a message.
    ``runners`` are the person's own connected machines, which ``/agent``
    needs read first (:func:`needs_machines`)."""
    parsed = parse(text.strip())
    if parsed is None:
        return None
    said = missing(parsed)
    if said is not None:
        return Refused(said)
    if actor is None:
        return Refused(READ_ONLY)
    match parsed.command.name:
        case "task":
            read = capture.read(value(parsed, "what"))
            return FileTask(capture.request(read, actor), capture.extra(read))
        case "memory":
            return _memory(parsed)
        case "thread":
            title = value(parsed, "title")
            key = keys.thread_key(title)
            if key is None:
                return Refused("Say what it's about in words, so it has a name.")
            return StartThread(key, title)
        case "agent":
            return _agent(parsed, runners or [])
        case "schedule":
            return _schedule(parsed, actor)
        case "engine":
            return _engine(parsed)
    return None


def needs_machines(text: str) -> bool:
    """Whether running ``text`` needs the person's machines read first."""
    parsed = parse(text.strip())
    return parsed is not None and parsed.command.name == "agent"


def _memory(parsed: Parsed) -> Plan | Refused:
    key = value(parsed, "key").rstrip("/")
    text = value(parsed, "text")
    if not key:
        # The app opens its editor dialog here, which asks where it goes; the
        # person's own editor can't, so the key comes first.
        return Refused(
            f"Say where it goes, as in /memory context/launch-plan: {usage(parsed.command)}"
        )
    problem = keys.key_problem(key)
    if problem is not None:
        return Refused(f"{problem} The key is folder/name, as in context/launch-plan.")
    return WriteMemory(key, text) if text else EditMemory(key)


def _agent(parsed: Parsed, runners: list[machines.Runner]) -> Plan | Refused:
    handle = machines.handle(value(parsed, "handle"))
    if not machines.handle_valid(handle):
        return Refused(_bad_handle(handle))
    program, named = value(parsed, "harness"), value(parsed, "machine")
    runner = machines.pick(runners, named, program)
    if runner is None:
        return Refused(
            f"None of your machines is called {named}."
            if named
            else "None of your machines is connected. Start `mycelium runner` on one."
        )
    if not runner.herdr:
        return Refused(machines.host_missing(runner))
    found = machines.program_on(runner, program)
    if found is None:
        can = [p.id for p in machines.launchable(runner)]
        also = f" It can start {', '.join(can)}." if can else ""
        return Refused(f"{runner.name} can't start {program}.{also}")
    folder = value(parsed, "folder")
    return StartAgent(
        runner, handle, found, machines.expand(folder, runner.roots) if folder else None
    )


def _schedule(parsed: Parsed, actor: str) -> Plan | Refused:
    draft = schedule.draft(parsed)
    if draft.owner is None:
        return Refused(f"Say which agent it wakes, as in @scout: {usage(parsed.command)}")
    timing = draft.timing or schedule.DEFAULT
    fields = {
        "name": schedule.name(draft.owner),
        "owner": draft.owner,
        "prompt": draft.prompt or "",
        "check": schedule.CHECK,
        "created_by": actor,
        **schedule.sends(timing),
    }
    return SaveSchedule(fields, draft.owner, timing, draft.prompt or "")


def _engine(parsed: Parsed) -> Plan | Refused:
    kind = value(parsed, "kind").lower()
    kinds = [e.value for e in ENGINES]
    if kind not in kinds:
        return Refused(f"There's no {kind} engine. It can be {', '.join(kinds)}.")
    handle = machines.handle(value(parsed, "handle") or kind)
    if not machines.handle_valid(handle):
        return Refused(_bad_handle(handle))
    return AddEngine(handle, kind)


def _bad_handle(handle: str) -> str:
    return f"@{handle} can't be a handle: use lowercase letters, digits, - and _."


def edited(key: str, shown: Shown, written: str) -> WriteMemory | Ran:
    """What the editor left at ``key``: a write of the version it opened on,
    or nothing to save when it's empty or as it was."""
    if not written.strip():
        return Ran(f"Nothing was written, so {key} wasn't saved.")
    if written == shown.text:
        return Ran(f"Nothing changed, so {key} wasn't saved.")
    return WriteMemory(key, written, shown.version)


def seen(plan: Plan | Refused, versions: Mapping[str, int] | None) -> Plan | Refused:
    """``plan`` with the version ``/``'s list showed for its page, as the
    app sends it; ``versions`` is None when the list hasn't been read."""
    if isinstance(plan, WriteMemory) and versions is not None:
        return replace(plan, seen=versions.get(plan.key))
    return plan


def asking(plan: Plan) -> Asking | None:
    """The question asked before ``plan`` runs; None for one that runs when sent.

    Only a schedule asks: there's no form here to show what it saves. An agent
    doesn't, as in the app, since the machine it starts on asks there, and
    one yes is enough."""
    match plan:
        case SaveSchedule(fields, owner, timing, prompt):
            told = f", telling it “{prompt}”" if prompt else ""
            return Asking(
                f"Wake @{owner} {schedule.words(timing)}?",
                f"This saves the schedule {fields['name']}: it wakes @{owner} "
                f"{schedule.words(timing)}{told}. Each wake is a turn it spends.",
                "Save",
                danger=False,
            )
    return None
