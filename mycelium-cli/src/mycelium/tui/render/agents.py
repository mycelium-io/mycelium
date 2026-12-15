# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The agents peek's lines: who's in the room (:mod:`..state.agents`), and an
agent's terminal when one is being watched.

An agent's row is its handle and what it's doing, most pressing first (whose
turn it is, whether it can reply, its pane's state), then who paused it and
what its terminal says it's on. Each row is one :class:`~rich.text.Text`, so a
row that hasn't changed isn't drawn again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style
from rich.text import Text

from mycelium.tui.render import peek
from mycelium.tui.render.peek import Line
from mycelium.tui.state.agents import Agent, Roster, groups, same, standing

if TYPE_CHECKING:
    from mycelium.tui.data.panes import Screen
    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.agents import Other, Person
    from mycelium.tui.state.model import Handle

#: How a person came to be in the room, as their row says it.
VIA = {
    "created": "made the room",
    "added": "added",
    "message": "posted here",
    "seeded": "here before rooms kept a list",
}

#: Above a watched terminal: where it comes from, and where it doesn't go.
LOCAL = "read on this machine · never sent to the hub"


def lines(roster: Roster, palette: Palette, you: Handle | None) -> list[Line]:
    """Who's here, the running agents first."""
    p = palette
    count = roster.members
    said = Text(f"{count} {'member' if count == 1 else 'members'}", Style(color=p.dim))
    out = [peek.head("Who's here", said, p)]
    sorted_ = groups(roster)
    for label, agents in (
        ("Active agents", sorted_.active),
        ("Engines", sorted_.engines),
        ("Idle agents", sorted_.idle),
    ):
        if agents:
            out.append(peek.heading(label, len(agents), p))
            out += [_agent(a, roster, p, you) for a in agents]
    if roster.people:
        out.append(peek.heading("People", len(roster.people), p))
        out += [_person(person, p, you) for person in roster.people]
    if roster.others:
        out.append(peek.heading("Others", len(roster.others), p))
        out += [_other(other, p) for other in roster.others]
    if not roster.agents and not roster.people and not roster.others:
        out.append(peek.quiet("No members yet.", p))
    return out


def screen(handle: Handle, shown: Screen | None, palette: Palette) -> list[Line]:
    """An agent's terminal, as it was last read on this machine."""
    p = palette
    out = [
        peek.head(f"@{handle}'s terminal", Text(LOCAL, Style(color=p.dim)), p, closes="esc back")
    ]
    if shown is None:
        return [*out, peek.quiet("reading…", p)]
    if shown.text is None:
        return [*out, peek.quiet(shown.why or "", p)]
    text = Text(shown.text.rstrip("\n"), Style(color=p.fg), no_wrap=True, overflow="crop")
    return [*out, Line(text, selectable=False)]


def _agent(agent: Agent, roster: Roster, p: Palette, you: Handle | None) -> Line:
    row = Text(no_wrap=True, overflow="ellipsis", end="")
    row.append(f"@{agent.handle}", Style(color=p.accent2, bold=True))
    said = standing(agent, roster)
    if said:
        row.append(f"  {said}", Style(color=_tone(said, p)))
    paused = roster.paused.get(agent.handle)
    if paused:
        row.append(f"  paused by @{paused}", Style(color=p.yellow))
    if agent.owner and not same(agent.owner, you):
        row.append(f"  @{agent.owner}'s", Style(color=p.faint))
    present = roster.present.get(agent.handle)
    if present is not None and present.wake_pending:
        row.append("  a mention waits", Style(color=p.dim))
    if present is not None and present.title:
        row.append(f"\n  {present.title}", Style(color=p.dim))
    if present is not None and present.can_reply is False and present.cant_reply_why:
        row.append(f"\n  {present.cant_reply_why}", Style(color=p.red))
    return Line(row, key=f"member:{agent.handle}", member=agent.handle)


def _person(person: Person, p: Palette, you: Handle | None) -> Line:
    row = Text(no_wrap=True, overflow="ellipsis", end="")
    row.append(f"@{person.handle}", Style(color=p.yellow, bold=True))
    if same(person.handle, you):
        row.append("  you", Style(color=p.accent))
    row.append(f"  {VIA.get(person.via, person.via)}", Style(color=p.faint))
    return Line(row, key=f"member:{person.handle}", member=person.handle)


def _other(other: Other, p: Palette) -> Line:
    row = Text(no_wrap=True, overflow="ellipsis", end="")
    row.append(f"@{other.handle}", Style(color=p.dim, bold=True))
    row.append("  holds a task" if other.holds_task else "  here", Style(color=p.faint))
    return Line(row, key=f"member:{other.handle}", member=other.handle)


def _tone(said: str, p: Palette) -> str:
    if said in {"waiting for input", "can't reply"}:
        return p.red
    if said == "working" or "floor" in said:
        return p.yellow
    if said == "done":
        return p.green
    return p.dim
