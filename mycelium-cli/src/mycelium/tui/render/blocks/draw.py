# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A frozen block, drawn by its type: a plain label where its content needs
one (a file's path, a log's range), its body, and its last row. The body folds after the lines a code block folds at where
messages fold; a diff shows its files' rows until the reader unfolds it."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from rich.console import Group, RenderableType

from mycelium.tui.render.blocks import diff, text, tree
from mycelium.tui.render.blocks.frame import last_row, more, quiet
from mycelium.tui.state.blocks.diff import Diff
from mycelium.tui.state.blocks.model import Block, Excerpt, Log, Run, argument
from mycelium.tui.state.blocks.tree import Tree

if TYPE_CHECKING:
    from mycelium.tui.render.palette import Palette


def draw(
    block: Block,
    palette: Palette,
    *,
    fold: int | None,
    now: datetime | None = None,
    unfolded: bool = False,
) -> RenderableType:
    """``block``, its body cut to ``fold`` lines (None for all of it)."""
    p = palette
    rows: list[RenderableType] = []
    if label := _label(block):
        rows.append(quiet([label], p))
    body = _body(block, p, now, unfolded=unfolded)
    if fold is not None and not unfolded and len(body) > fold:
        body = [*body[: fold - 1], more(len(body) - fold + 1, p)]
    rows += body
    if (closing := last_row(block, _ending(block), p, now)) is not None:
        rows.append(closing)
    return Group(*rows)


def _label(block: Block) -> str:
    """What a block's content can't say for itself: which file an excerpt is
    from, and which commits a log lists."""
    match block.drawn:
        case Excerpt() as drawn:
            return drawn.path
        case Log():
            return argument(block.source, "range") or ""
    return ""


def _body(
    block: Block, p: Palette, now: datetime | None, *, unfolded: bool
) -> list[RenderableType]:
    match block.drawn:
        case Tree() as drawn:
            return tree.body(drawn, p)
        case Diff() as drawn:
            return diff.body(drawn, p, unfolded=unfolded)
        case Run() as drawn:
            return text.run(block, drawn, p)
        case Excerpt() as drawn:
            return text.excerpt(drawn, p)
        case Log() as drawn:
            return text.log(drawn, p, now)
    return text.plain(block, p)


def _ending(block: Block) -> list[str]:
    match block.drawn:
        case Tree() | Diff() as drawn:
            return tree.ending(drawn)
        case Log() as drawn:
            return text.more_commits(drawn)
    return []
