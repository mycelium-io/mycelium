# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The colors the TUI draws with, by what each is for.

Every renderable and the Textual theme (:mod:`..ui.theme`) read one
:class:`Palette`, so the chat, its chrome and the composer change together
when the person switches between light and dark.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    dark: bool
    #: The window.
    bg: str
    #: A raised surface: a dialog, the open thread's header.
    panel: str
    #: Hairlines and borders.
    border: str
    #: The quietest hairline, between rows.
    rule: str
    #: Body text.
    fg: str
    #: Secondary text: times, labels, a silent mention.
    dim: str
    #: Text that should nearly disappear: hints, a code block's language.
    faint: str
    #: Links, mentions, keys, what can be acted on.
    accent: str
    #: A quote's bar and other second marks.
    accent2: str
    green: str
    yellow: str
    red: str
    #: The row under the cursor, a chip's background.
    sel: str
    #: A code block's background, and inline code's color.
    code: str
    code_fg: str
    #: The Pygments theme code blocks are colored with.
    syntax: str
    #: One color per thread running at once, in the stream's gutter.
    lanes: tuple[str, ...]


DARK = Palette(
    dark=True,
    bg="#0d0f17",
    panel="#131726",
    border="#2a3150",
    rule="#1e2337",
    fg="#d9dce8",
    dim="#7b819b",
    faint="#4a5070",
    accent="#6ee7ff",
    accent2="#9d8cff",
    green="#7ee787",
    yellow="#f2cc60",
    red="#ff7b72",
    sel="#1f2a4f",
    code="#1b2136",
    code_fg="#ffb4e6",
    syntax="github-dark",
    lanes=("#56d4dd", "#e3b341", "#b392f0", "#56d364", "#f78166", "#79c0ff", "#ff9bce", "#c3e88d"),
)

LIGHT = Palette(
    dark=False,
    bg="#fbfbfd",
    panel="#f2f3f8",
    border="#d3d7e4",
    rule="#e2e5ee",
    fg="#1c1f2e",
    dim="#636a84",
    faint="#a3a9bf",
    accent="#0a7ea4",
    accent2="#5140d6",
    green="#1a7f37",
    yellow="#9a6700",
    red="#cf222e",
    sel="#e2e7ff",
    code="#eceef6",
    code_fg="#a3216f",
    syntax="default",
    lanes=("#1b7c83", "#9a6700", "#8250df", "#1a7f37", "#bc4c00", "#0969da", "#bf3989", "#4d7a1f"),
)


def of(*, dark: bool) -> Palette:
    return DARK if dark else LIGHT
