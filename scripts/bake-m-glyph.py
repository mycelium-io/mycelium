# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Bake the glass "m" from the app icon into the cells the TUI's opening
sweep draws, so the TUI needs no image library to draw it.

Each cell is a character from a light-to-dense ramp, picked by the glyph's
brightness there, in the glyph's own color there (lifted a little, so dark
veins still read on a dark terminal). Run it again when the icon changes:

    uv run --with pillow scripts/bake-m-glyph.py

It writes ``mycelium-cli/src/mycelium/tui/art/m.json``: ``rows`` as strings,
and for each row the color of each cell as hex, ``""`` where it's blank.
"""

from __future__ import annotations

import json
from pathlib import Path

# Pillow isn't in any lockfile: this is run by hand with it (above, and
# scripts/README.md). scripts/ is type-checked against the standard library
# alone, so this is unresolvable by construction.
from PIL import Image  # ty: ignore[unresolved-import]

ROOT = Path(__file__).resolve().parents[1]
GLYPH = ROOT / "mycelium-desktop" / "src-tauri" / "icons" / "source" / "glyph.png"
OUT = ROOT / "mycelium-cli" / "src" / "mycelium" / "tui" / "art" / "m.json"

#: Light to dense.
RAMP = " .:-=+*#%@"
#: How many cells wide.
COLS = 54
#: A pixel fainter than this is outside the glyph.
SOLID = 90


def bake() -> dict[str, object]:
    im = Image.open(GLYPH).convert("RGBA")
    box = im.getchannel("A").point(lambda a: 255 if a > 40 else 0).getbbox()  # noqa: PLR2004
    im = im.crop(box)
    w, h = im.size
    rows = round(COLS * h / w / 2)  # a cell is about twice as tall as it's wide
    small = im.resize((COLS, rows), Image.Resampling.LANCZOS)
    chars: list[str] = []
    colors: list[list[str]] = []
    for y in range(rows):
        line, hues = [], []
        for x in range(COLS):
            r, g, b, a = small.getpixel((x, y))
            if a < SOLID:
                line.append(" ")
                hues.append("")
                continue
            lum = (0.3 * r + 0.55 * g + 0.15 * b) / 255
            # Inside the glass never drops below '-', so dark blue reads as solid.
            line.append(RAMP[max(3, min(len(RAMP) - 1, 3 + round(lum * (len(RAMP) - 4))))])
            hues.append(
                "#{:02x}{:02x}{:02x}".format(*(min(255, int(c * 1.15 + 18)) for c in (r, g, b)))
            )
        chars.append("".join(line))
        colors.append(hues)
    return {
        "source": "mycelium-desktop/src-tauri/icons/source/glyph.png",
        "rows": chars,
        "colors": colors,
    }


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(bake(), separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")  # noqa: T201
