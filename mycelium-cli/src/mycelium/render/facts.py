# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where a block ran: the checkout's branch and HEAD, whether it had
uncommitted changes, when, and who saved it.

Read once per save with fixed git commands and no shell, so a block's output
can be judged later against the code it came from.
"""

from __future__ import annotations

import re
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


def dir_from(top: Path, cwd: Path) -> str:
    """``cwd`` as a path from ``top`` with ``/`` between its parts: empty at the
    top. Both are resolved first, so a symlinked folder reads as the checkout's."""
    rel = cwd.resolve().relative_to(top.resolve())
    return "" if rel == Path() else rel.as_posix()


#: A GitHub remote, as git takes one: ``https://[user[:token]@]github.com/o/n``,
#: ``git@github.com:o/n`` or ``ssh://git@github.com[:port]/o/n``, ``.git`` or not.
_GITHUB_REMOTE = re.compile(
    r"^(?:https?://(?:[^@/]+@)?github\.com/"
    r"|ssh://(?:[^@/]+@)?github\.com(?::\d+)?/"
    r"|[^@/\s]+@github\.com:)"
    r"(?P<owner>[A-Za-z0-9][A-Za-z0-9-]*)/(?P<name>[A-Za-z0-9._-]+?)(?:\.git)?/?$"
)


def github_repo(remote: str | None) -> str | None:
    """``owner/name`` when ``remote`` is a GitHub repository, else None. Only
    the name is kept: a remote's URL can carry a token, and the name is all a
    reader needs to link to GitHub."""
    m = _GITHUB_REMOTE.match((remote or "").strip())
    # A name of only dots is a path step, not a repository.
    if m is None or not m.group("name").strip("."):
        return None
    return f"{m.group('owner')}/{m.group('name')}"


def run_facts(cwd: Path, handle: str) -> dict[str, Any]:
    """The facts every block in this save carries, in the contract's order;
    each block adds its own ``exit_code``. ``dirty`` is whether the checkout
    had uncommitted changes to tracked files; ``repo`` is the checkout's
    ``origin`` on GitHub, as ``owner/name``, or None."""
    status = git(["status", "--porcelain", "--untracked-files=no"], cwd)
    return {
        "head": _one(["rev-parse", "HEAD"], cwd),
        "branch": _one(["rev-parse", "--abbrev-ref", "HEAD"], cwd),
        "dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "handle": handle,
        "repo": github_repo(_one(["remote", "get-url", "origin"], cwd)),
    }
