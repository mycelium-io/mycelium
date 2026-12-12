# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the block tests share: the contract's examples, and drawing a
memory's text with its blocks."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.style import Style
from rich.text import Text

from mycelium.tui.data.blocks import frozen
from mycelium.tui.render.markdown import Context, render
from mycelium.tui.render.palette import DARK
from mycelium.tui.state.blocks.interactive import Acted
from mycelium.tui.state.blocks.model import BlockRef, source_key

CONTRACT: dict[str, Any] = json.loads(
    (Path(__file__).resolve().parents[4] / "contracts" / "render-blocks.json").read_text()
)
EXAMPLES: list[dict[str, Any]] = CONTRACT["examples"]
TREE = next(e for e in EXAMPLES if e["type"] == "git-tree")
RUN = next(e for e in EXAMPLES if e["type"] == "test-run" and e["facts"]["exit_code"] == 0)
FAILED = next(e for e in EXAMPLES if e["type"] == "test-run" and e["facts"]["exit_code"])
LIB = "mycelium-frontend/src/lib"

#: When these are drawn: two hours after the tree ran.
NOW = datetime(2026, 12, 12, 11, 30, tzinfo=UTC)


def facts(entry: dict[str, Any], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    """``entry`` with its facts changed."""
    return {**entry, "facts": {**entry["facts"], **more}}


def fence(source: str, language: str = "mycelium-render") -> str:
    return f"```{language}\n{source}\n```\n"


def check(source: str = "") -> str:
    """A check's fence: the contract's example, or ``source``."""
    return fence(source or CHECK, "mycelium-check")


def follow_up(source: str = "") -> str:
    """A follow-up's fence: the contract's example, or ``source``."""
    return fence(source or FOLLOW_UP, "mycelium-follow-up")


def context(  # noqa: PLR0913 - what a drawing is made from
    entries: list[dict[str, Any]],
    *,
    open_: bool = True,
    acted: Mapping[BlockRef, Acted] | None = None,
    unfolded: frozenset[str] = frozenset(),
) -> Context:
    found = {source_key(b.source): b for b in frozen.blocks({frozen.KEY: entries})}
    return Context(DARK, open=open_, blocks=found, acted=acted or {}, unfolded=unfolded, now=NOW)


def plain(  # noqa: PLR0913 - what a drawing is made from
    text: str,
    entries: list[dict[str, Any]],
    *,
    open_: bool = True,
    width: int = 90,
    acted: Mapping[BlockRef, Acted] | None = None,
    unfolded: frozenset[str] = frozenset(),
) -> str:
    console = Console(width=width, color_system=None, record=True)
    console.print(render(text, context(entries, open_=open_, acted=acted, unfolded=unfolded)))
    return "\n".join(line.rstrip() for line in console.export_text().splitlines())


def styled(text: str, entries: list[dict[str, Any]], **more: Any) -> Text:  # noqa: ANN401
    """The drawing as one Text, styles kept, to find what a word is drawn in."""
    console = Console(width=90, color_system="truecolor")
    out = Text()
    for line in console.render_lines(render(text, context(entries, **more))):
        for seg in line:
            out.append(seg.text, seg.style or Style())
        out.append("\n")
    return out


def color_of(drawing: Text, word: str) -> str | None:
    at = drawing.plain.index(word)
    for span in drawing.spans:
        style = span.style if isinstance(span.style, Style) else Style.parse(span.style)
        if span.start <= at < span.end and style.color is not None:
            return style.color.triplet.hex if style.color.triplet else None
    return None


DIFF = next(e for e in EXAMPLES if e["type"] == "git-diff")
SHOW = next(e for e in EXAMPLES if e["type"] == "git-show")
LOG = next(e for e in EXAMPLES if e["type"] == "git-log" and e["data"] is not None)
LOG_FAILED = next(e for e in EXAMPLES if e["type"] == "git-log" and e["data"] is None)

ACTIONS: dict[str, Any] = CONTRACT["interactive"]
ACTED = {e["fence"]: e for e in ACTIONS["examples"]}
#: A check's and a follow-up's fence text, and what a reader did to each.
CHECK = ACTED["mycelium-check"]["source"]
FOLLOW_UP = ACTED["mycelium-follow-up"]["source"]
TICKED = ACTED["mycelium-check"]["action"]
FILED = ACTED["mycelium-follow-up"]["action"]
