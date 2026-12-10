# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The stream peek's lines (:mod:`..state.stream`), one row each.

A row is the time, the lanes' gutter, then what happened: a message's first
line after who said it, a board change in the words the chat's notices use
(:mod:`.labels`), or a memory saved. A thread's message carries its task's
name in its lane's color. Each row is one :class:`~rich.text.Text`, so a row
that hasn't changed compares equal and isn't drawn again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text

from mycelium.tui.render import labels, peek
from mycelium.tui.render.peek import Line
from mycelium.tui.render.rows import clock
from mycelium.tui.state.model import MemoryKey, Notice, Said, Saved
from mycelium.tui.state.stream import Lane, lanes

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import date, datetime

    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state import stream as model
    from mycelium.tui.state.model import Episode, Handle

#: A task's name beside its thread's messages, at most this long.
TAG = 18


def lines(  # noqa: PLR0913 - everything a stream row is drawn from
    stream: tuple[model.Line, ...],
    palette: Palette,
    now: datetime,
    *,
    title_of: Callable[[Episode], str | None],
    people: frozenset[Handle] = frozenset(),
) -> list[Line]:
    """The peek, oldest at the top: a day's heading where the day changes."""
    p = palette
    laid = lanes(stream, len(p.lanes))
    threads = len(laid)
    said = f"{len(stream)} {'line' if len(stream) == 1 else 'lines'}"
    if threads:
        said += f" · {threads} {'thread' if threads == 1 else 'threads'}"
    out = [peek.head("Stream", Text(said, Style(color=p.dim)), p)]
    if not stream:
        out.append(peek.quiet("Nothing has happened here yet.", p))
        return out
    width = 1 + max((lane.column for lane in laid), default=-1)
    day: date | None = None
    for at, line in enumerate(stream):
        today = line.event.at.astimezone().date()
        if today != day:
            day = today
            out.append(
                Line(Text(day_label(today, now), Style(color=p.dim, bold=True)), selectable=False)
            )
        drawn = Text(no_wrap=True, overflow="ellipsis", end="")
        drawn.append(f"{clock(line.event.at)} ", Style(color=p.faint))
        drawn.append_text(_gutter(at, line, laid, width, p))
        drawn.append_text(_body(line, laid, p, title_of, people))
        out.append(_line(line, drawn))
    return out


def day_label(day: date, now: datetime) -> str:
    """``Today``, ``Yesterday``, or the weekday and date, with the year when
    it isn't this one's."""
    here = now.astimezone().date()
    if day == here:
        return "Today"
    if (here - day).days == 1:
        return "Yesterday"
    said = f"{day:%A}, {day:%b} {day.day}"
    return said if day.year == here.year else f"{said}, {day.year}"


def _line(line: model.Line, drawn: Text) -> Line:
    """What enter does on a row: a thread's line opens its thread, a saved
    memory its page, a channel message puts the chat's cursor on it."""
    event = line.event
    entry = event.entry
    memory = entry.key if isinstance(entry, Saved) else None
    names = MemoryKey(entry.key) if isinstance(entry, Notice) and entry.key else memory
    message = entry.id if isinstance(entry, Said) and event.episode is None else None
    return Line(
        drawn,
        episode=event.episode,
        key=str(event.id),
        memory=memory,
        names=names,
        message=message,
    )


def _gutter(at: int, line: model.Line, laid: tuple[Lane, ...], width: int, p: Palette) -> Text:
    """A column per thread running at once: a dot on the thread's own lines,
    a rule while it runs past others."""
    gutter = Text()
    for column in range(width):
        lane = next((ln for ln in laid if ln.column == column and ln.first <= at <= ln.last), None)
        if lane is None:
            gutter.append(" ")
        else:
            mark = "●" if lane.episode == line.event.episode else "│"
            gutter.append(mark, Style(color=p.lanes[lane.color]))
    if width:
        gutter.append(" ")
    return gutter


def _body(
    line: model.Line,
    laid: tuple[Lane, ...],
    p: Palette,
    title_of: Callable[[Episode], str | None],
    people: frozenset[Handle],
) -> Text:
    event = line.event
    entry = event.entry
    body = Text()
    if isinstance(entry, Said):
        if event.episode is not None:
            lane = next(ln for ln in laid if ln.episode == event.episode)
            body.append(f"{_tag(title_of(event.episode))} ", Style(color=p.lanes[lane.color]))
        person = entry.sender in people
        body.append(f"@{entry.sender} ", Style(color=p.yellow if person else p.accent2, bold=True))
        # A conductor post's prose is its members' prompt; its line is what
        # a person watching needs, as in the chat.
        if entry.conductor:
            body.append(entry.conductor, Style(color=p.dim, italic=True))
        else:
            body.append(first_line(entry.text), Style(color=p.fg))
    elif isinstance(entry, Notice):
        tone = _tones(p).get(labels.tone(entry), p.accent)
        body.append("◆ ", Style(color=tone))
        body.append(labels.label(entry), Style(color=tone, bold=True))
        body.append(f" {entry.title or entry.key}", Style(color=p.fg))
        detail = labels.detail(entry)
        if detail:
            body.append(f"  {detail}", Style(color=p.dim))
    elif isinstance(entry, Saved):
        body.append("saved ", Style(color=p.dim))
        body.append(entry.key, Style(color=p.fg))
        if entry.by:
            body.append(f"  by @{entry.by}", Style(color=p.dim))
    if line.more:
        body.append(f"  ×{1 + len(line.more)}", Style(color=p.faint))
    return body


def first_line(text: str) -> str:
    """A message's first line with words in it, without bold markers."""
    lines = (s.strip() for s in text.splitlines())
    line = next((s for s in lines if s and s not in {"-", "*"}), "")
    return line.replace("**", "")


def _tag(title: str | None) -> str:
    name = title or "a thread"
    return name if len(name) <= TAG else f"{name[: TAG - 1].rstrip()}…"


def _tones(p: Palette) -> Mapping[str, str]:
    return {"green": p.green, "yellow": p.yellow, "red": p.red, "quiet": p.dim, "accent": p.accent}
