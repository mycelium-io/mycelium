# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's page in the peek, laid out as the app's memory page is
(``components/memory-detail.tsx``): its key, then "v3 · who · when" and its
tags, then its text as markdown, then where it links ("Links to") and what
links to it ("Referenced by"). A link is a row: enter opens that memory's page.
Each of its blocks is a row of its own, so enter can offer what to do with
it: tick a check, file a follow-up, unfold a diff.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime

from rich.console import Group
from rich.style import Style
from rich.table import Table
from rich.text import Text

from mycelium.tui.render import peek
from mycelium.tui.render.markdown import Context, parts
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.peek import Line
from mycelium.tui.render.when import ago
from mycelium.tui.state.blocks.model import source_key
from mycelium.tui.state.memory import Link, Page


def lines(  # noqa: PLR0913 - what a page is drawn from
    page: Page,
    palette: Palette,
    now: datetime,
    *,
    threads: Mapping[str, tuple[str, str | None]] | None = None,
    memory_keys: frozenset[str] = frozenset(),
    addresses: Mapping[str, str] | None = None,
    deeper: bool = False,
    unfolded: frozenset[str] = frozenset(),
) -> list[Line]:
    """The page, top to bottom. ``deeper`` is whether esc goes back a page
    rather than closing the peek; ``unfolded`` the blocks the reader
    unfolded, by their fence's text."""
    p = palette
    out = [
        peek.head(page.key, facts(page, p, now), p, closes="esc back" if deeper else "esc close")
    ]
    ctx = _context(page, p, now, threads, unfolded, memory_keys, addresses or {})
    for drawn, block in parts(page.text, ctx):
        if block is None:
            out.append(Line(Group(Text(), drawn), selectable=False))
        else:
            out.append(Line(Group(Text(), drawn), key=f"block:{block}", block=block))
    if page.outbound:
        out.append(peek.heading("Links to", len(page.outbound), p))
        out += [_link(link, "→", "out", p) for link in page.outbound]
    if page.backlinks:
        out.append(peek.heading("Referenced by", len(page.backlinks), p))
        out += [_link(link, "←", "in", p) for link in page.backlinks]
    return out


def _context(
    page: Page,
    palette: Palette,
    now: datetime,
    threads: Mapping[str, tuple[str, str | None]] | None,
    unfolded: frozenset[str],
    memory_keys: frozenset[str],
    addresses: Mapping[str, str],
) -> Context:
    frozen = {source_key(b.source): b for b in page.blocks}
    return Context(
        palette,
        threads or {},
        memory_keys,
        addresses,
        open=True,
        blocks=frozen,
        acted=page.acted,
        unfolded=unfolded,
        now=now,
    )


def facts(page: Page, palette: Palette, now: datetime) -> Text:
    """``v3 · @ada · 2h``, then its tags."""
    p = palette
    said = [f"v{page.version}"]
    if page.by:
        said.append(f"@{page.by}")
    if moved := ago(page.updated_at, now):
        said.append(moved)
    out = Text(" · ".join(said), Style(color=p.dim))
    for tag in page.tags:
        out.append(f"  {tag}", Style(color=p.faint))
    return out


def _link(link: Link, arrow: str, way: str, p: Palette) -> Line:
    grid = Table.grid(expand=True, padding=(0, 1), pad_edge=False)
    grid.add_column(no_wrap=True)
    grid.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    grid.add_column(justify="right", no_wrap=True)
    broken = link.error is not None
    grid.add_row(
        Text(f"  {arrow}", Style(color=p.faint)),
        Text(link.label, Style(color=p.faint if broken else p.accent)),
        Text(link.error if broken else link.kind, Style(color=p.red if broken else p.faint)),
    )
    # A link to nothing has no page to open, but can still be named.
    opens = None if broken else link.key
    return Line(grid, key=f"{way}:{link.label}", memory=opens, names=link.key)
