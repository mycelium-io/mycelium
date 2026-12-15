# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The Textual themes, made from the palettes the renderables use."""

from __future__ import annotations

from textual.theme import Theme

from mycelium.tui.render.palette import DARK, LIGHT, Palette

DARK_NAME, LIGHT_NAME = "mycelium-dark", "mycelium-light"


def theme(palette: Palette) -> Theme:
    return Theme(
        name=DARK_NAME if palette.dark else LIGHT_NAME,
        dark=palette.dark,
        primary=palette.accent,
        secondary=palette.accent2,
        accent=palette.accent,
        foreground=palette.fg,
        background=palette.bg,
        surface=palette.bg,
        panel=palette.panel,
        success=palette.green,
        warning=palette.yellow,
        error=palette.red,
        variables=variables(palette),
    )


def variables(palette: Palette) -> dict[str, str]:
    """The stylesheet's own variables (``styles.tcss``)."""
    return {
        "rule": palette.border,
        "rule-dim": palette.rule,
        "faint": palette.faint,
        "dim": palette.dim,
        "sel": palette.sel,
        "footer-key-foreground": palette.accent,
        "input-cursor-background": palette.accent,
        "input-selection-background": palette.sel,
    }


THEMES = (theme(DARK), theme(LIGHT))
