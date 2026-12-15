# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What reaches the person's terminal: never an escape sequence from a room.

Any agent or tool in a room writes the messages, memories, task titles and
handles the CLI prints, and Rich passes an escape sequence in that text to the
terminal as it is. An OSC 52 would write the person's clipboard (some
terminals allow it without asking), an OSC 0 retitle their window, an OSC 8
draw a link whose address isn't its text. So:

- Every console the CLI prints with is this module's :class:`Console`. It
  takes control characters out of the text it draws, and drops any link from
  its styles: the CLI draws no link of its own, so one there came from text
  that was read as markup. Rich's own colours and cursor moves are added after
  the text, so they're untouched. ``tests/test_terminal.py`` fails on a module
  that makes a console of Rich's own.
- Every plain line goes through :func:`echo` and :func:`secho`, Typer's own
  cleaned for a terminal, keeping only its colours (:func:`keeping_colour`):
  into a pipe or a file the text is as it is, so stored text read out
  (``memory get``) is exactly what's stored. The same test fails on a
  ``typer.echo`` outside this module.

JSON output needs neither: JSON writes a control character as ``\\u001b``.
"""

from __future__ import annotations

import re
import sys
from typing import TYPE_CHECKING, Any

import typer
from rich.console import Console as RichConsole
from rich.segment import Segment

if TYPE_CHECKING:
    from collections.abc import Iterable

    from rich.console import ConsoleOptions, RenderableType

#: C0 but newline and tab, DEL, and C1: everything a terminal may act on.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def clean(text: str) -> str:
    """``text`` with no control character but newline and tab."""
    return CONTROL.sub("", text)


class Console(RichConsole):
    """Rich's console, drawing no control character or link from what it's given."""

    def render(
        self, renderable: RenderableType, options: ConsoleOptions | None = None
    ) -> Iterable[Segment]:
        for segment in super().render(renderable, options):
            yield _safe(segment)


def _safe(segment: Segment) -> Segment:
    if segment.control:
        # Rich's own: a cursor move or a clear, from a live display.
        return segment
    text, style = segment.text, segment.style
    if CONTROL.search(text):
        text = clean(text)
    if style is not None and style.link:
        style = style.update_link(None)
    if text is segment.text and style is segment.style:
        return segment
    return Segment(text, style)


def echo(
    message: object = None, *, err: bool = False, nl: bool = True, color: bool | None = None
) -> None:
    """``typer.echo``, cleaned when it goes to a terminal: as it is into a pipe
    or a file, so stored text read out (``memory get``) is exactly what's stored."""
    typer.echo(_for(message, err=err), nl=nl, err=err, color=color)


def secho(message: object = None, *, err: bool = False, nl: bool = True, **style: Any) -> None:  # noqa: ANN401
    """``typer.secho``, cleaned the same way; its colour is added after."""
    typer.secho(_for(message, err=err), nl=nl, err=err, **style)


#: A colour, as ``typer.style`` writes one: ``ESC [ 1;31 m``.
_SGR = re.compile(r"\x1b\[([0-9;]*)m")


def keeping_colour(text: str) -> str:
    """``text`` with no control character but newline and tab, except the
    colours in it (``typer.style``'s, around room text in ``room search``):
    a colour can't write the clipboard, set a title, move the cursor or draw a
    link. One that would hide text (conceal) is taken out too."""
    kept: list[str] = []
    at = 0
    for colour in _SGR.finditer(text):
        kept.append(clean(text[at : colour.start()]))
        if not _conceals(colour.group(1)):
            kept.append(colour.group(0))
        at = colour.end()
    kept.append(clean(text[at:]))
    return "".join(kept)


def _conceals(params: str) -> bool:
    codes = params.split(";")
    i = 0
    while i < len(codes):
        if codes[i] in ("38", "48"):
            # A colour by number or by RGB: its own numbers follow.
            i += 3 if codes[i + 1 : i + 2] == ["5"] else 5
            continue
        if codes[i] == "8":
            return True
        i += 1
    return False


def to_terminal(*, err: bool = False) -> bool:
    """Whether a plain line goes to a terminal (stderr's with ``err``)."""
    return (sys.stderr if err else sys.stdout).isatty()


def _for(message: object, *, err: bool) -> object:
    if not isinstance(message, str):
        return message
    return keeping_colour(message) if to_terminal(err=err) else message
