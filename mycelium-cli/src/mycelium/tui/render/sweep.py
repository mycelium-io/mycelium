# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""One frame of the opening sweep (:mod:`..state.sweep`) as text to draw."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.color import Color
from rich.style import Style
from rich.text import Text

if TYPE_CHECKING:
    from mycelium.tui.state.sweep import Frame


def drawn(frame: Frame) -> Text:
    out = Text(no_wrap=True)
    for i, row in enumerate(frame):
        if i:
            out.append("\n")
        for cell in row:
            if cell.color is None:
                out.append(cell.char)
            else:
                out.append(cell.char, Style(color=Color.from_rgb(*cell.color), bold=cell.bold))
    return out
