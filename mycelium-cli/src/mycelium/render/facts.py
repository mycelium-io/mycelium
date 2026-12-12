# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where a block ran: the checkout's branch and HEAD, whether it had
uncommitted changes, when, and who saved it.

Read once per save with fixed git commands and no shell, so a block's output
can be judged later against the code it came from.
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GIT_TIMEOUT_S = 20


def git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """``git <args>`` in ``cwd``, captured, never through a shell, and never
    asking for anything (no pager, no prompt)."""
    return subprocess.run(
        ["git", "--no-pager", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=GIT_TIMEOUT_S,
        check=False,
        env=_quiet_env(),
    )


def _quiet_env() -> dict[str, str]:
    import os

    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat", "PAGER": "cat"}


def _one(args: list[str], cwd: Path) -> str | None:
    done = git(args, cwd)
    return done.stdout.strip() or None if done.returncode == 0 else None


def top_of(cwd: Path) -> str | None:
    """The top of the checkout ``cwd`` is in, or None outside one."""
    return _one(["rev-parse", "--show-toplevel"], cwd)


def run_facts(cwd: Path, handle: str) -> dict[str, Any]:
    """The facts every block in this save carries, in the contract's order;
    each block adds its own ``exit_code``. ``dirty`` is whether the checkout
    had uncommitted changes to tracked files."""
    status = git(["status", "--porcelain", "--untracked-files=no"], cwd)
    return {
        "head": _one(["rev-parse", "HEAD"], cwd),
        "branch": _one(["rev-parse", "--abbrev-ref", "HEAD"], cwd),
        "dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "handle": handle,
    }
