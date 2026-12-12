# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The TUI's opening: a band of light sweeps across the glass "m" from the
app icon while a room is read, as a logo lights up as it passes, when the
TUI starts and each time it switches room.

The art is baked from the icon into cells, each a character in the
glyph's own color there (``scripts/bake-m-glyph.py``, :mod:`..data.art`).
This works out each frame's colors: cells the band hasn't reached are the
icon plate's indigo, the band itself is near white, and once it has passed a
cell is its own color. Twelve frames at 30 ms and then the settled logo. A
room still being read after that keeps the band glinting across the lit logo
(:func:`glints`) until it is, then the logo settles and goes.

It plays only where it can be seen as meant (:func:`plays`): not with
``NO_COLOR``, not without 24-bit color, not in a terminal too small for the
art; and in a shot only when the scene asks for it (:class:`Opening`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

#: How many frames the band takes to cross, and how long each is shown.
FRAMES = 12
FRAME_MS = 30
#: Half the band's width, in cells.
BAND = 7.0
#: The icon plate's indigo, for cells the band hasn't reached.
UNLIT = (22, 30, 92)
#: The band at its brightest.
HIGHLIGHT = (235, 255, 255)
#: Room the art needs around it: a margin each side, a row above and below.
MARGIN = (4, 2)
#: Characters dense enough to be drawn bold once lit.
_DENSE = "%@#"

type Rgb = tuple[int, int, int]


@dataclass(frozen=True)
class Art:
    """The baked glyph: each row's characters, and each cell's color (None
    where it's blank)."""

    rows: tuple[str, ...]
    colors: tuple[tuple[Rgb | None, ...], ...]

    @property
    def size(self) -> tuple[int, int]:
        """Columns and rows."""
        return (max((len(r) for r in self.rows), default=0), len(self.rows))


@dataclass(frozen=True)
class Cell:
    char: str
    color: Rgb | None
    bold: bool = False


type Frame = tuple[tuple[Cell, ...], ...]


@dataclass(frozen=True)
class Opening:
    """That the opening plays: as it does when the TUI starts, or held on one
    frame for a shot (``held``; :data:`FRAMES` for the settled logo)."""

    held: int | None = None


def frame(art: Art, progress: float, *, lit: bool = False) -> Frame:
    """The cells when the band is ``progress`` of the way across, top left
    to bottom right (past 1, every cell its own color). ``lit``: the cells
    the band hasn't reached are already their own color, as on a glint."""
    cols, rows = art.size
    span = cols + rows * 2 + BAND * 2
    front = progress * span - BAND
    out = []
    for row, (chars, colors) in enumerate(zip(art.rows, art.colors, strict=True)):
        cells = []
        for col, (char, own) in enumerate(zip(chars, colors, strict=True)):
            if own is None:
                cells.append(Cell(char, None))
                continue
            # Rows count double, as a cell is twice as tall as it's wide, so
            # the band crosses at a true diagonal.
            at = col + row * 2
            strength = max(0.0, 1 - abs(at - front) / BAND)
            color = _between(own, HIGHLIGHT, strength)
            ahead = at > front and not lit
            if ahead:
                color = _between(UNLIT, color, 0.15 + 0.85 * strength)
            cells.append(Cell(char, color, strength > 0.5 or (not ahead and char in _DENSE)))  # noqa: PLR2004
        out.append(tuple(cells))
    return tuple(out)


def frames(art: Art) -> list[Frame]:
    """Every frame in turn, the settled logo last."""
    return [frame(art, (i + 1) / (FRAMES + 1)) for i in range(FRAMES)] + [settled(art)]


def glints(art: Art) -> list[Frame]:
    """One more pass of the band across the lit logo, the settled logo last:
    what plays, again and again, while a room is still being read."""
    return [frame(art, (i + 1) / (FRAMES + 1), lit=True) for i in range(FRAMES)] + [settled(art)]


def settled(art: Art) -> Frame:
    return frame(art, 2.0)


def plays(env: Mapping[str, str], size: tuple[int, int], art: Art) -> bool:
    """Whether the opening plays in a terminal of ``size`` (columns, rows)
    with ``env``: it needs color (``NO_COLOR`` unset or empty), 24-bit color
    (``COLORTERM``, as terminals that have it say), and room for the art."""
    if env.get("NO_COLOR") or env.get("TERM") == "dumb":
        return False
    if env.get("COLORTERM", "").lower() not in {"truecolor", "24bit"}:
        return False
    cols, rows = art.size
    return size[0] >= cols + MARGIN[0] * 2 and size[1] >= rows + MARGIN[1] * 2


def _between(a: Rgb, b: Rgb, t: float) -> Rgb:
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )
