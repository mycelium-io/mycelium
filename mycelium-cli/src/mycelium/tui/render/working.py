# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The line over the composer while someone works: the app's spore
(``components/responding-mark.tsx``) beside "@builder is working…", with a
light sweeping across the words (``.responding-shimmer``). The glyphs, their
pace and the sweep's are frozen in ``contracts/responding-mark.json``."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.color import Color, blend_rgb
from rich.style import Style
from rich.text import Text

from mycelium.tui.state.working import names, verb

if TYPE_CHECKING:
    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.working import Working

#: A spore's life, one glyph a frame: a dot that swells to a ring, bursts into
#: a star, and settles back to a dot.
FRAMES = ("·", "∙", "•", "∘", "○", "◌", "◍", "✺", "✹", "✸", "✷", "✶", "✦", "∗")
#: What a spore shows when it doesn't move.
STILL = "•"
#: How long each glyph shows.
FRAME_MS = 110
#: How long the light takes to cross the words once.
SWEEP_S = 2.4
#: How far each row's spore is ahead of the one above, so they don't beat in step.
STAGGER = 4


def lines(working: Working, step: int | None, p: Palette) -> Text:
    """One row for those working where you are, then one for each other
    thread. ``step`` is how many frames have passed; None draws it still."""
    rows: list[Text] = []
    if working.here:
        rows.append(_row(f"{names(working.here)} {verb(working.here)} working…", step, 0, p))
    for i, there in enumerate(working.elsewhere, start=1):
        row = _row(
            f"{names(there.handles)} {verb(there.handles)} working in ", step, i * STAGGER, p
        )
        row.append(there.title, Style(color=p.accent))
        rows.append(row)
    out = Text("\n").join(rows)
    out.no_wrap = True
    out.overflow = "ellipsis"
    return out


def spore(step: int | None, offset: int = 0) -> str:
    return STILL if step is None else FRAMES[(step + offset) % len(FRAMES)]


def _row(words: str, step: int | None, offset: int, p: Palette) -> Text:
    row = Text(spore(step, offset), Style(color=p.accent))
    row.append(" ")
    row.append_text(sweep(words, None if step is None else step * FRAME_MS / 1000, p))
    return row


def sweep(words: str, seconds: float | None, p: Palette) -> Text:
    """``words`` in the dim color, with a band of the foreground color
    crossing them every :data:`SWEEP_S`; all dim when ``seconds`` is None.

    As the app's gradient: 250% of the words wide, lit at its middle and
    fading over a tenth of its width each side, moving right to left from
    100% to -150%, so the band crosses left to right."""
    if seconds is None or not words:
        return Text(words, Style(color=p.dim))
    dim = Color.parse(p.dim).get_truecolor()
    lit = Color.parse(p.fg).get_truecolor()
    n = len(words)
    width = 2.5 * n
    half = 0.1 * width
    phase = (seconds % SWEEP_S) / SWEEP_S
    # The gradient's middle, in characters from the words' left edge.
    middle = width / 2 - (1 - 2.5 * phase) * (width - n)
    out = Text()
    for i, ch in enumerate(words):
        near = max(0.0, 1 - abs(i + 0.5 - middle) / half)
        out.append(ch, Style(color=Color.from_triplet(blend_rgb(dim, lit, near))))
    return out
