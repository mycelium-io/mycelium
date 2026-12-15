# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Which of the person's machines ``/agent`` starts on, with which agent
program, in which folder: the app's ``pickMachine``, ``launchable`` and the
launch dialog's handle and folder rules (``lib/runners.ts``,
``components/launch-agent-dialog.tsx``).

Only the person's own connected machines are ever here
(:func:`..data.machines.mine`), so another person's computer is never named.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: A handle the hub will store.
_HANDLE = re.compile(r"[a-z0-9][a-z0-9_-]*")
#: A home folder at the start of a path.
_HOME = re.compile(r"/(?:Users|home)/[^/]+")
_HOME_AT_START = re.compile(r"\A/(?:Users|home)/[^/]+(?=/|\Z)")
_TILDE = re.compile(r"~(?:/|\Z)")
#: What a host is called, and how it's started, when it isn't running.
_HOSTS = {
    "herdr": ("herdr", "Install it from https://herdr.dev and start it"),
    "omnigent": ("Omnigent", "Start it there with `omnigent start`"),
}


@dataclass(frozen=True)
class Program:
    """An agent program a machine has: its id, its name, its version."""

    id: str
    name: str
    version: str = ""
    #: Whether the machine can start it now.
    launchable: bool = False


@dataclass(frozen=True)
class Runner:
    """One of the person's connected machines."""

    id: str
    label: str
    #: What it starts agents in, and whether that's running there.
    host: str = "herdr"
    herdr: bool = False
    #: The folders it works in, the first one first.
    roots: tuple[str, ...] = ()
    programs: tuple[Program, ...] = ()

    @property
    def name(self) -> str:
        return self.label or self.id


def handle(typed: str) -> str:
    """A handle as typed, as the hub will store it: no ``@``, lowercase."""
    return typed.strip().removeprefix("@").lower()


def handle_valid(typed: str) -> bool:
    return _HANDLE.fullmatch(handle(typed)) is not None


def launchable(runner: Runner) -> list[Program]:
    """The programs ``runner`` can start now: none while its host isn't
    running. Sorted by name, case aside, as the app's localeCompare sorts."""
    if not runner.herdr:
        return []
    return sorted(
        (p for p in runner.programs if p.launchable), key=lambda p: (p.name.casefold(), p.name)
    )


def pick(runners: list[Runner], named: str, program: str) -> Runner | None:
    """The machine an ``/agent`` starts on: the one named, else the first
    that can start ``program``, else the first whose host is running."""
    if named:
        n = named.lower()
        return next((r for r in runners if n in {r.id.lower(), r.label.lower()}), None)
    p = program.lower()
    return next(
        (r for r in runners if any(p in {f.id, f.name.lower()} for f in launchable(r))),
        next((r for r in runners if r.herdr), runners[0] if runners else None),
    )


def program_on(runner: Runner, typed: str) -> Program | None:
    t = typed.lower()
    return next((p for p in launchable(runner) if t in {p.id, p.name.lower()}), None)


def host_name(runner: Runner) -> str:
    """What the program ``runner`` starts agents in is called."""
    return _host(runner)[0]


def host_missing(runner: Runner) -> str:
    """What a machine whose host isn't running is told."""
    host, start = _host(runner)
    return f"{host} isn't running on {runner.name}. {start}, then this machine can start agents."


def _host(runner: Runner) -> tuple[str, str]:
    host = runner.host or "herdr"
    return _HOSTS.get(host, (host, f"Start {host} there"))


def expand(typed: str, roots: tuple[str, ...]) -> str:
    """A folder as typed (``~/code`` allowed) as the path the machine checks."""
    home = next((m.group() for r in roots if (m := _HOME.match(r))), None)
    if home is None or not _TILDE.match(typed):
        return typed
    return home + typed[1:]


def tilde(path: str) -> str:
    """A path with its home folder said as ``~``."""
    return _HOME_AT_START.sub("~", path, count=1)
