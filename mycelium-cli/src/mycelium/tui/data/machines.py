# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Which agents run on the person's own machines, as the app's agents panel
works it out: a runner is theirs when it's this computer's, or when they own
it. Any other machine is left out, even by its id, so the TUI never names
another person's computer (the app's ``lib/my-machines.ts``).

This is what the TUI shows, not what keeps a machine safe: a runner asks the
person at it before it starts anything a hub sends.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from mycelium.tui.state.agents import Machine, same
from mycelium.tui.state.model import Handle

if TYPE_CHECKING:
    from mycelium_backend_client.models import AgentRead, RunnerRead


def here(path: Path | None = None) -> str | None:
    """This computer's runner id, if ``mycelium runner`` has ever run here.
    Read only: unlike the runner's own ``runner_id``, it makes nothing, not
    even ``~/.mycelium``."""
    path = path or Path.home() / ".mycelium" / "runner" / "id"
    try:
        return path.read_text("utf-8").strip() or None
    except OSError:
        return None


def mine(runners: Iterable[RunnerRead], *, here: str | None, me: Handle | None) -> dict[str, str]:
    """The person's own runners, by id, with the name each goes by."""
    out: dict[str, str] = {}
    for r in runners:
        owner = r.owner if isinstance(r.owner, str) else None
        if r.id == here or same(Handle(owner.removeprefix("@")) if owner else None, me):
            out[r.id] = r.label or r.id
    return out


def running(agents: Iterable[AgentRead], mine: Mapping[str, str]) -> Mapping[Handle, Machine]:
    """Each agent one of the person's machines started, and which one."""
    out = {
        Handle(a.handle.removeprefix("@")): Machine(a.runner, mine[a.runner])
        for a in agents
        if isinstance(a.runner, str) and a.runner in mine
    }
    return MappingProxyType(out)
