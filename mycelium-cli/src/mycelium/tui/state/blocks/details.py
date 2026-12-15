# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a frozen block's Details say: everything about its run that isn't
drawn on it. The block shows its content, how long ago it ran and a failed
run's exit code; the command, its type, the commit, branch, who, the exact
time and whether the checkout was clean are here, one to a row."""

from __future__ import annotations

from dataclasses import dataclass

from mycelium.tui.state.blocks.model import Block, Excerpt


@dataclass(frozen=True)
class Detail:
    name: str
    value: str


def details(block: Block) -> list[Detail]:
    """``block``'s details, in the order a reader asks them, leaving out
    what wasn't recorded."""
    f = block.facts
    said = [Detail("Command", block.command), Detail("Type", block.type)]
    if isinstance(block.drawn, Excerpt):
        said += _excerpt(block.drawn)
    said += [Detail("Commit", f.head or ""), Detail("Branch", f.branch or "")]
    if f.dirty is not None:
        said.append(Detail("Checkout", "uncommitted changes" if f.dirty else "clean"))
    said.append(Detail("By", f"@{f.handle}" if f.handle else ""))
    if f.at is not None:
        said.append(Detail("Ran", f"{f.at.astimezone():%Y-%m-%d %H:%M}"))
    if f.exit_code is not None:
        said.append(Detail("Exit code", str(f.exit_code)))
    return [d for d in said if d.value]


def _excerpt(said: Excerpt) -> list[Detail]:
    """The commit a file was shown at, and which of its lines."""
    out = [Detail("Shown at", said.at or "")]
    if said.lines:
        first, last = said.lines[0][0], said.lines[-1][0]
        span = f"line {first}" if first == last else f"lines {first}–{last}"
        out.append(Detail("Lines", span + (f" of {said.file_lines}" if said.file_lines else "")))
    return out
