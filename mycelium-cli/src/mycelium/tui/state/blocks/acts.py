# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What enter on a block of a memory's page offers.

A diff unfolds or folds; any frozen block copies the command it ran, and
opens its Details (:mod:`.details`), which is where what isn't drawn on the
block is read. A
check ticks or unticks; a follow-up files as a task, or, once filed, opens
that task. Ticking and filing are writes, so a reader with no handle is
offered neither.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from mycelium.tui.state.blocks.diff import Diff
from mycelium.tui.state.blocks.interactive import (
    Check,
    FollowUp,
    Interactive,
    acted_on,
    interactive,
)
from mycelium.tui.state.blocks.model import Block, source_key
from mycelium.tui.state.memory import Page


class BlockAct(StrEnum):
    UNFOLD = "unfold"
    FOLD = "fold"
    COPY_COMMAND = "copy-command"
    DETAILS = "details"
    TICK = "tick"
    UNTICK = "untick"
    FILE = "file"
    OPEN_TASK = "open-task"
    COPY_SOURCE = "copy-source"


@dataclass(frozen=True)
class Offer:
    act: BlockAct
    label: str
    detail: str = ""


@dataclass(frozen=True)
class Found:
    """A block of the page, as enter finds it by its fence's text."""

    key: str
    frozen: Block | None = None
    written: Interactive | None = None


def find(page: Page, key: str) -> Found:
    """The block on ``page`` whose fence's text is ``key``: its frozen block,
    else the check or follow-up it writes."""
    frozen = next((b for b in page.blocks if source_key(b.source) == key), None)
    if frozen is not None:
        return Found(key, frozen=frozen)
    written = interactive(key)
    if written is not None:
        return Found(key, written=acted_on(written, page.acted.get(key)))
    return Found(key)


def title(found: Found) -> str:
    """What the menu says it's for: the type of a frozen block, the text of
    a check or the title of a follow-up."""
    match found:
        case Found(frozen=Block() as block):
            return block.type
        case Found(written=Check() as check):
            return f"Check: {check.text}"
        case Found(written=FollowUp() as follow):
            return f"Follow-up: {follow.title}"
    return "A block not rendered yet"


def offers(found: Found, *, unfolded: bool, can_write: bool) -> list[Offer]:
    """What enter offers for ``found``, in order."""
    match found:
        case Found(frozen=Block() as block):
            out: list[Offer] = []
            if isinstance(block.drawn, Diff):
                out.append(
                    Offer(BlockAct.FOLD, "Fold the diff", "its files' rows only")
                    if unfolded
                    else Offer(BlockAct.UNFOLD, "Unfold the diff", "every line")
                )
            if block.command:
                out.append(Offer(BlockAct.COPY_COMMAND, "Copy the command", block.command))
            out.append(Offer(BlockAct.DETAILS, "Details", "the command, commit, branch, who, when"))
            return out
        case Found(written=Check() as check):
            if not can_write:
                return []
            if check.ticked is not None:
                return [Offer(BlockAct.UNTICK, "Untick it", f"ticked by @{check.ticked.by}")]
            return [Offer(BlockAct.TICK, "Tick it", _for(check.reader))]
        case Found(written=FollowUp() as follow):
            if follow.filed is not None:
                return [Offer(BlockAct.OPEN_TASK, "Open its task", follow.filed.key)]
            if not can_write:
                return []
            return [Offer(BlockAct.FILE, "File it as a task", _for(follow.reader))]
    return [Offer(BlockAct.COPY_SOURCE, "Copy the block", "not rendered yet")]


def _for(reader: str | None) -> str:
    return f"for @{reader}" if reader else ""
