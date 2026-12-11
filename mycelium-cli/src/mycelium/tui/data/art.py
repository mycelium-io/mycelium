# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The glass "m" the opening sweeps across (:mod:`..state.sweep`), read from
the cells baked from the app icon (``art/m.json``, made by
``scripts/bake-m-glyph.py``), so drawing it needs no image library."""

from __future__ import annotations

import json
from functools import cache
from importlib import resources

from mycelium.tui.state.sweep import Art, Rgb


@cache
def m() -> Art:
    baked = json.loads(resources.files("mycelium.tui").joinpath("art/m.json").read_text("utf-8"))
    return Art(
        rows=tuple(baked["rows"]),
        colors=tuple(tuple(_rgb(c) for c in row) for row in baked["colors"]),
    )


def _rgb(hex_color: str) -> Rgb | None:
    if not hex_color:
        return None
    return (int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16))
