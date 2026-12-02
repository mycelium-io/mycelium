# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Antigravity CLI (agy)."""

from __future__ import annotations

import json
from dataclasses import dataclass

from mycelium.integrations.agents.base import AgentKind

#: agy's allow rule for one command and what follows it: a ``command(...)``
#: rule matches by prefix, and the command it allows runs outside agy's
#: terminal sandbox, which is what lets `mycelium` reach the hub.
_ALLOW_MYCELIUM = {"permissions": {"allow": ["command(mycelium)"]}}


@dataclass(frozen=True)
class Agy(AgentKind):
    def launch_args(self) -> list[str]:
        # It asks before a command it hasn't been allowed, and an agent stopped
        # at a prompt on its first `mycelium await` never takes its turn. So the
        # one command it needs is allowed for this session only: agy's
        # `--settings` takes settings.json keys that are never saved, so the
        # person's own settings are left alone.
        args: list[str] = []
        if self.offers("--settings"):
            args += ["--settings", json.dumps(_ALLOW_MYCELIUM, separators=(",", ":"))]
        # And it runs in its own auto mode, which decides on each action itself
        # rather than stopping to ask. Never --dangerously-skip-permissions.
        if self.offers("--mode", "auto"):
            args += ["--mode", "auto"]
        return args
