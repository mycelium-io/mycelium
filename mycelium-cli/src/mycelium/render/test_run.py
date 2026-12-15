# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The ``test-run`` block: a test command's summary line and exit code.

What a reader needs from a test run is whether it passed and how much ran,
which every runner says in one line near the end. :func:`summary_of` finds
that line in the output; the exit code says the rest.
"""

from __future__ import annotations

import re

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

#: Lines a test runner ends with: pytest, vitest, jest, mocha, go, cargo, rspec.
_SUMMARY = re.compile(
    r"(\b\d+ (passed|failed|errors?|skipped|pending|passing|failing)\b"
    r"|^\s*Tests?:?\s+\d+"
    r"|^\s*test result:"
    r"|^(ok|FAIL)\s+\S+"
    r"|\b\d+ examples?, \d+ failures?)",
    re.IGNORECASE,
)

#: How many of the last lines are kept from a run that failed, so the reason
#: is there without opening a terminal.
FAILED_TAIL = 20


def clean(output: str) -> list[str]:
    """The output's lines, without colors or trailing space."""
    return [_ANSI.sub("", line).rstrip() for line in output.splitlines()]


def summary_of(output: str) -> str:
    """The runner's summary line: the last line that reads like one, else the
    last line that says anything, else empty."""
    lines = [line for line in clean(output) if line.strip()]
    for line in reversed(lines):
        if _SUMMARY.search(line):
            return line.strip().strip("=").strip()
    return lines[-1].strip() if lines else ""


def tail_of(output: str, n: int = FAILED_TAIL) -> list[str]:
    """The last ``n`` lines that say anything, with tabs as spaces."""
    return [line.expandtabs(4) for line in clean(output) if line.strip()][-n:]


def text_of(command: str, data: dict, exit_code: int | None) -> str:
    """The run as plain text, for the TUI and the save's digest: the command,
    its summary, its exit code, and on a failure the lines that say why."""
    lines = [f"$ {command}", data["summary"] or "(no output)", f"exit {exit_code}"]
    return "\n".join([*lines, *data["tail"]])
