# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A command's signature, drawn over the draft while it's typed, as the
app's composer draws it: ``/agent <handle> <harness> [folder] [machine]``
with the argument being typed lit and those already given quieter, and
under it what that argument is (or, on the command's name, what the
command does)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text

from mycelium.tui.state.commands.signatures import slot

if TYPE_CHECKING:
    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.commands.signatures import Parsed


def signature(parsed: Parsed, palette: Palette) -> Text:
    command = parsed.command
    line = Text(f"/{command.name}", Style(color=palette.fg, bold=True))
    for i, (arg, given) in enumerate(zip(command.args, parsed.args, strict=True)):
        line.append(" ")
        if i == parsed.active:
            style = Style(color=palette.accent, bold=True)
        elif given is not None and given.value:
            style = Style(color=palette.faint)
        else:
            style = Style(color=palette.dim)
        line.append(slot(arg), style)
    about = parsed.arg.about if parsed.arg is not None else command.about
    line.append("\n")
    line.append(about, Style(color=palette.dim))
    return line
