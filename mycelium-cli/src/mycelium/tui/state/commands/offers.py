# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the argument being typed can be, as the app's composer offers it
(``choicesFor``): the engines for ``/engine``, the room's memories and
folders for ``/memory``, the agents and timings for ``/schedule``, and for
``/agent`` the person's own machines, what each can start and the folders it
works in."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from mycelium.tui.state.commands import keys, machines, schedule
from mycelium.tui.state.commands.choices import Choice, match
from mycelium.tui.state.commands.signatures import value
from mycelium.tui.state.completion.mentions import who
from mycelium.tui.state.completion.typing import Offer
from mycelium.tui.state.model import MemberKind

if TYPE_CHECKING:
    from collections.abc import Mapping

    from mycelium.tui.state.commands.signatures import Parsed, Source
    from mycelium.tui.state.model import Handle, Member

#: The most a list offers; typing narrows it.
MOST = 8

#: The engines the hub runs, and what each does, in the order offered.
ENGINES = (
    Choice("conductor", "Runs a protocol inside a task, giving the floor one step at a time."),
    Choice("synthesizer", "Distills the room's conversation into memory."),
    Choice("persona", "Plays a member in character, from its notes, and remembers."),
    Choice(
        "worker",
        "Takes work off the board in its own checkout, asks for review, resolves it.",
    ),
    Choice(
        "verifier",
        "Checks what agents say about approvals and merges against this room's records, "
        "and notes what it can't find.",
    ),
    Choice("hello", "Answers once and writes nothing. Proves the path works."),
)

#: A program's version that says its name again: ``2.1.2 (Claude Code)``.
_NAMED_VERSION = re.compile(r"\s*\([^)]*\)\s*\Z")


@dataclass(frozen=True)
class Known:
    """What the composer knows that arguments are picked from."""

    keys: tuple[str, ...] = ()
    members: Mapping[Handle, Member] = field(default_factory=dict)
    #: The person's own connected machines.
    runners: tuple[machines.Runner, ...] = ()


def offered(parsed: Parsed, typed: str, known: Known) -> list[Offer]:
    """What the argument at the cursor can be, matching ``typed`` (its word up
    to the cursor). A value typed out in full offers nothing, so enter sends."""
    arg = parsed.arg
    if arg is None or arg.choices is None or parsed.word is None:
        return []
    found = values(arg.choices, parsed, known)
    if any(not c.is_open and c.value == parsed.word.value for c in found):
        return []
    return [
        Offer(
            f"arg:{c.value}",
            c.value,
            c.value,
            f"{arg.name} · {c.about}" if c.about else arg.name,
            keep=c.is_open,
        )
        for c in match(found, typed)[:MOST]
    ]


def values(source: Source, parsed: Parsed, known: Known) -> list[Choice]:  # noqa: PLR0911 - one per source
    """The values an argument from ``source`` can take, as things stand."""
    runners = list(known.runners)
    match source:
        case "engine":
            return list(ENGINES)
        case "memory-key":
            return keys.choices(known.keys, parsed.word.value if parsed.word else "")
        case "machine":
            return [Choice(r.id, _machine(r)) for r in runners]
        case "harness":
            return _programs(runners, value(parsed, "machine"))
        case "folder":
            r = machines.pick(runners, value(parsed, "machine"), value(parsed, "harness"))
            return [Choice(machines.tilde(root), r.name) for root in r.roots] if r else []
        case "agent":
            # The agents a schedule can wake: the room's agents, not its engines.
            return [
                Choice(f"@{m.handle}", who(m))
                for m in sorted(known.members.values(), key=lambda m: m.handle)
                if m.kind is MemberKind.AGENT
            ]
        case "timing":
            return list(schedule.TIMINGS)


def _machine(runner: machines.Runner) -> str:
    label = runner.label if runner.label != runner.id else ""
    return " · ".join(s for s in (label, machines.host_name(runner)) if s)


def _programs(runners: list[machines.Runner], named: str) -> list[Choice]:
    """What the machines can start, each once, on the first that can; only
    the named machine's when one is named."""
    if named:
        on = machines.pick(runners, named, "")
        runners = [on] if on else []
    seen: dict[str, Choice] = {}
    for r in runners:
        for p in machines.launchable(r):
            if p.id not in seen:
                version = f" {_NAMED_VERSION.sub('', p.version)}" if p.version else ""
                seen[p.id] = Choice(p.id, f"{p.name}{version} on {r.name}")
    return list(seen.values())
