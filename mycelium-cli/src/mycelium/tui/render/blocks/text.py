# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The frozen blocks drawn as lines: a ``test-run``'s summary and last
lines, a ``git-show`` excerpt with its real line numbers, a ``git-log``'s
commits one to a row, and any type the TUI doesn't know as its plain text."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.console import RenderableType
from rich.style import Style
from rich.syntax import Syntax
from rich.text import Text

from mycelium.tui.render.blocks.frame import APART, SHORT_HEAD, line, plain_lines
from mycelium.tui.render.pieces import Prefixed
from mycelium.tui.render.when import ago
from mycelium.tui.state.blocks.model import Block, Commit, Excerpt, Log, Run, passed

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

    from mycelium.tui.render.palette import Palette


def run(block: Block, said: Run, p: Palette) -> list[RenderableType]:
    """The summary in green or red by the exit code, then the last lines."""
    ok = passed(block)
    color = p.fg if ok is None else p.green if ok else p.red
    out = [line(Text(said.summary, Style(color=color, bold=True)), p)]
    out += [line(Text(tail, Style(color=p.dim)), p) for tail in said.tail]
    return out


def excerpt(said: Excerpt, p: Palette) -> list[RenderableType]:
    """Each line after its real number, colored as its file's language."""
    if not said.lines:
        return []
    code = "\n".join(text for _, text in said.lines)
    syntax = Syntax(
        code, Syntax.guess_lexer(said.path, code), theme=p.syntax, background_color=p.code
    )
    colored = syntax.highlight(code).split("\n", allow_blank=True)
    gutter = max(len(str(n)) for n, _ in said.lines)
    out: list[RenderableType] = []
    for (n, _), text in zip(said.lines, colored, strict=False):
        first = Text(str(n).rjust(gutter) + "  ", Style(color=p.faint))
        text.expand_tabs(4)
        out.append(line(Prefixed(text, first, Text(" " * first.cell_len)), p))
    return out


def where(said: Excerpt) -> list[str]:
    """``src/pay.py at d9bc967`` and ``lines 40–43 of 358``, over a
    ``git-show``, to be joined and broken between."""
    out = [f"{said.path} at {said.at[:SHORT_HEAD]}" if said.at else said.path]
    if said.lines:
        first, last = said.lines[0][0], said.lines[-1][0]
        span = f"line {first}" if first == last else f"lines {first}–{last}"
        out.append(span + (f" of {said.file_lines}" if said.file_lines else ""))
    return out


def more_commits(said: Log) -> list[str]:
    """``3 more commits`` when the range holds more than were kept."""
    hidden = (said.total or 0) - len(said.commits)
    if hidden <= 0:
        return []
    return [f"{hidden} more commit{'' if hidden == 1 else 's'}"]


def log(said: Log, p: Palette, now: datetime | None) -> list[RenderableType]:
    """A commit to a row: its short SHA and subject, then who made it and
    when, in a column as wide as the widest, so the subject is what's cut."""
    who = [_who(c, now) for c in said.commits]
    width = max((cell_len(w) for w in who), default=0)
    return [line(_CommitRow(c, w, width, p), p) for c, w in zip(said.commits, who, strict=True)]


def _who(commit: Commit, now: datetime | None) -> str:
    """``@builder · 2h``: the handle from its trailer, else the git name."""
    said = [f"@{commit.handle}" if commit.handle else commit.author]
    if now is not None and (when := ago(commit.at, now)):
        said.append(when)
    return APART.join(w for w in said if w)


class _CommitRow:
    def __init__(self, commit: Commit, who: str, who_width: int, p: Palette) -> None:
        self.commit, self.who, self.who_width, self.p = commit, who, who_width, p

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        p = self.p
        room = options.max_width - SHORT_HEAD - 2 - (self.who_width + 2 if self.who else 0)
        subject = Text(self.commit.subject, Style(color=p.fg))
        subject.truncate(max(1, room), overflow="ellipsis")
        out = Text(self.commit.sha[:SHORT_HEAD], Style(color=p.accent))
        out.append("  ")
        out.append_text(subject)
        if self.who:
            out.append(" " * max(2, room - subject.cell_len + 2))
            out.append(self.who.rjust(self.who_width), Style(color=p.dim))
        out.no_wrap = True
        out.overflow = "crop"
        yield out


def plain(block: Block, p: Palette) -> list[RenderableType]:
    return [line(Text(text, Style(color=p.code_fg)), p) for text in plain_lines(block.text)]
