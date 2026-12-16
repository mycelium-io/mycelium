# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Each kind of timeline row (:mod:`..state.timeline`), drawn.

A row is a time in the gutter and what happened beside it. A message has its
sender over its markdown, folded past :data:`MESSAGE_FOLD` lines until it's
opened, then what hangs under it: where it was sent from, its reactions, and
the thread started from it. A ping, a notice and what coordination raised are
one line each.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.style import Style
from rich.table import Table
from rich.text import Text

from mycelium.tui.render import labels, when
from mycelium.tui.render.markdown import Context, render
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.pieces import Folded
from mycelium.tui.state.model import Handle, MessageThread, Said
from mycelium.tui.state.timeline import (
    DayRow,
    MessageRow,
    NoticeRow,
    PingRow,
    RaisedRow,
    Row,
    SavedRow,
)

#: How many lines a message shows before it folds, unless it's open.
MESSAGE_FOLD = 12
#: The time's column, and the indent everything beside it starts at.
GUTTER = 7


@dataclass(frozen=True)
class Look:
    """What drawing rows needs to know about the room."""

    palette: Palette
    #: Handles that are people, drawn apart from agents.
    people: frozenset[Handle] = frozenset()
    #: A thread's short id to its episode and title (:class:`.markdown.Context`).
    threads: Mapping[str, tuple[str, str | None]] = field(default_factory=dict)
    #: The room's memory keys and the person's ``[links]`` (:class:`.markdown.Context`).
    memory_keys: frozenset[str] = frozenset()
    addresses: Mapping[str, str] = field(default_factory=dict)
    #: When it's drawn, so a day reads as "Today" or "Yesterday"; None draws
    #: every day by its date.
    now: datetime | None = None

    def text(self, color: str, *, bold: bool = False, italic: bool = False) -> Style:
        return Style(color=color, bold=bold or None, italic=italic or None)


def row(drawn: Row, look: Look, *, open_: bool = False, lit: str | None = None) -> RenderableType:
    """One row; ``lit`` is words in a message to light, what its menu has chosen."""
    match drawn:
        case MessageRow():
            return message(drawn, look, open_=open_, lit=lit)
        case PingRow():
            return ping(drawn, look)
        case NoticeRow():
            return notice(drawn, look)
        case SavedRow():
            return saved(drawn, look)
        case RaisedRow():
            return raised(drawn, look)
        case DayRow():
            return day(drawn, look)


def day(drawn: DayRow, look: Look) -> Text:
    """The day the rows under it were said, as the stream says it."""
    said = (
        when.day_label(drawn.day, look.now) if look.now else f"{drawn.day:%A, %b} {drawn.day.day}"
    )
    return Text(said, look.text(look.palette.dim, bold=True))


def message(
    drawn: MessageRow, look: Look, *, open_: bool, lit: str | None = None
) -> RenderableType:
    p = look.palette
    said = drawn.said
    parts: list[RenderableType] = []
    if not drawn.continued:
        parts.append(_header(said, look))
    if said.conductor and not open_:
        parts.append(_indent(Text(said.conductor, look.text(p.dim, italic=True))))
    else:
        ctx = Context(p, look.threads, look.memory_keys, look.addresses, open=open_, lit=lit)
        body = render(said.text, ctx)
        if not open_:
            body = Folded(body, MESSAGE_FOLD, lambda n: _more(n, look))
        parts.append(_indent(body))
    under = [
        line
        for line in (
            _context(said, look),
            _reactions(said, look),
            _thread(drawn.thread, look) if drawn.thread else None,
        )
        if line is not None
    ]
    parts += [_indent(line) for line in under]
    return Group(*parts)


#: The most of a thread's title a thread message's line gives it, so what was
#: said has the room.
PING_TITLE = 28


def ping(drawn: PingRow, look: Look) -> RenderableType:
    """A thread message's line in the room: who, the thread, and the first
    line of what they said, on one line as the app draws it; the message
    itself is in the thread, which enter opens."""
    p = look.palette
    line = Text(no_wrap=True, overflow="ellipsis")
    line.append("▸ ", look.text(p.accent))
    line.append(f"@{drawn.sender} ", look.text(p.fg, bold=True))
    title = drawn.title or "a thread"
    if len(title) > PING_TITLE:
        title = f"{title[: PING_TITLE - 1].rstrip()}…"
    line.append(title, look.text(p.accent))
    line.append("  ")
    line.append(drawn.quote, look.text(p.fg))
    if drawn.count > 1:
        line.append(f" · {drawn.count} messages", look.text(p.faint))
    return _hanging(drawn.at, line, look)


def notice(drawn: NoticeRow, look: Look) -> RenderableType:
    p = look.palette
    moved = drawn.notice
    color = {"green": p.green, "yellow": p.yellow, "red": p.red, "quiet": p.dim}.get(
        labels.tone(moved), p.accent
    )
    line = Text()
    line.append("◆ ", look.text(color))
    line.append(labels.label(moved), look.text(color, bold=True))
    line.append("  ")
    line.append(moved.title or moved.key, look.text(p.fg))
    said = labels.detail(moved)
    if said:
        line.append(f"  {said}", look.text(p.dim))
    return _hanging(drawn.at, line, look)


def raised(drawn: RaisedRow, look: Look) -> RenderableType:
    p = look.palette
    line = Text()
    agreed = drawn.raised.type == "coordination_consensus"
    mark = "✓ " if agreed else "- " if drawn.raised.type == "coordination_leave" else "+ "
    line.append(mark, look.text(p.green if agreed else p.dim))
    line.append(drawn.raised.text, look.text(p.dim))
    return _hanging(drawn.at, line, look)


#: What a memory line says happened, by its kind.
SAVED_SAYS = {
    "memory-created": "saved a new memory",
    "setting-changed": "changed a setting",
    "file-uploaded": "added a file",
}


def saved(drawn: SavedRow, look: Look) -> RenderableType:
    """A memory saved, as the app's line says it: who, what they did, and the
    memory by name; its key too, when the name isn't the key. Enter opens it."""
    p = look.palette
    memory = drawn.saved
    version = f"version {memory.version}" if memory.version is not None else "a new version"
    said = SAVED_SAYS.get(drawn.kind, f"saved {version}")
    key = str(memory.key)
    by_name = drawn.kind in {"setting-changed", "file-uploaded"}
    name = key.split("/", 1)[-1] if by_name else memory.title or key
    line = Text()
    line.append("◇ ", look.text(p.dim))
    if memory.by:
        line.append(f"@{memory.by} ", look.text(p.fg, bold=True))
    line.append(f"{said} ", look.text(p.dim))
    line.append(name, look.text(p.accent))
    if name != key:
        line.append(f" · {key}", look.text(p.faint))
    return _hanging(drawn.at, line, look)


def clock(at: datetime) -> str:
    """A row's time, in the person's own zone."""
    return at.astimezone().strftime("%H:%M")


def _header(said: Said, look: Look) -> Text:
    p = look.palette
    line = _gutter(said.at, look)
    person = said.sender in look.people
    line.append(f"@{said.sender}", look.text(p.yellow if person else p.accent2, bold=True))
    if said.kind == "direct":
        line.append("  direct", look.text(p.faint))
    if said.edited:
        line.append("  edited", look.text(p.faint))
    return line


def _gutter(at: datetime, look: Look) -> Text:
    return Text(clock(at).ljust(GUTTER), look.text(look.palette.faint))


def _context(said: Said, look: Look) -> Text | None:
    if said.context is None:
        return None
    p = look.palette
    chip = Text(f" ⌖ {said.context.label} ", Style(color=p.accent, bgcolor=p.sel))
    chip.append(f"  {said.context.scheme}", look.text(p.faint))
    return chip


def _reactions(said: Said, look: Look) -> Text | None:
    if not said.reactions:
        return None
    p = look.palette
    line = Text()
    for i, reaction in enumerate(said.reactions):
        if i:
            line.append(" ")
        line.append(f" {reaction.emoji} {len(reaction.by)} ", Style(color=p.dim, bgcolor=p.panel))
    return line


def _thread(thread: MessageThread, look: Look) -> Text:
    p = look.palette
    replies = thread.replies
    line = Text("↳ ", look.text(p.accent))
    if replies.count == 0:
        line.append(thread.title, look.text(p.accent))
        return line
    line.append(
        f"{replies.count} {'reply' if replies.count == 1 else 'replies'}",
        look.text(p.accent, bold=True),
    )
    if replies.repliers:
        line.append(f"  {', '.join(f'@{h}' for h in replies.repliers)}", look.text(p.dim))
    if replies.last:
        line.append(f"  {replies.last}", look.text(p.faint))
    line.no_wrap = True
    line.overflow = "ellipsis"
    return line


def _more(hidden: int, look: Look) -> Text:
    p = look.palette
    more = Text("⋯ ", look.text(p.accent))
    more.append(f"{hidden} more lines · enter shows them", look.text(p.dim))
    return more


def _indent(body: RenderableType) -> RenderableType:
    return Padding(body, (0, 0, 0, GUTTER))


def _hanging(at: datetime, body: Text, look: Look) -> Table:
    """A one-line row: its time in the gutter, and its text beside it, wrapped
    under itself rather than back under the time."""
    line = Table.grid(expand=True)
    line.add_column(width=GUTTER, no_wrap=True)
    line.add_column(ratio=1)
    line.add_row(_gutter(at, look), body)
    return line
