# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The schedules and links peeks' lines (:mod:`..state.schedules`,
:mod:`..state.links`).

A schedule's row is its name, whose it is and how often it runs, then its
state, its next run and what its last run did, as the app's table has them.
A web link's row is its host and its title or address, then who posted it,
where and when. References are grouped by scheme, each as the room last wrote
it and how many messages named it. Every row is one line.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from rich.style import Style
from rich.text import Text

from mycelium.tui.render import peek
from mycelium.tui.render.peek import Line
from mycelium.tui.render.when import ago
from mycelium.tui.state.found import Said
from mycelium.tui.state.links import Links, Reference, WebLink, by_scheme
from mycelium.tui.state.schedules import RESULTS, Schedule, until

if TYPE_CHECKING:
    from datetime import datetime

    from mycelium.tui.render.palette import Palette


def schedules(listed: tuple[Schedule, ...], palette: Palette, now: datetime) -> list[Line]:
    p = palette
    running = sum(s.state == "active" for s in listed)
    paused = sum(s.state == "paused" for s in listed)
    counts = [f"{running} running" if running else "none running"]
    if paused:
        counts.append(f"{paused} paused")
    said = Text(" · ".join(counts), Style(color=p.dim))
    out = [peek.head("Schedules", said, p)]
    if not listed:
        return [*out, peek.quiet("No agent has a schedule here.", p)]
    return out + [_schedule(s, p, now) for s in listed]


def _schedule(s: Schedule, p: Palette, now: datetime) -> Line:
    row = Text(no_wrap=True, overflow="ellipsis", end="")
    row.append(s.name, Style(color=p.fg, bold=True))
    row.append(f"  @{s.owner}", Style(color=p.accent2))
    row.append(f"  {s.when}", Style(color=p.dim))
    if s.check:
        row.append(f" · {s.check}", Style(color=p.faint))
    row.append("\n  ")
    tone = {"active": p.accent, "paused": p.yellow}.get(s.state, p.faint)
    row.append(f"● {s.state}", Style(color=tone))
    if s.paused_by:
        row.append(f" by @{s.paused_by}", Style(color=p.faint))
    if s.state == "active":
        row.append(f"  next {until(s.next_run, now)}", Style(color=p.dim))
    if s.last_run and s.last_result:
        tone = p.red if s.last_result == "error" else p.dim
        row.append(f"  last {RESULTS.get(s.last_result, s.last_result)}", Style(color=tone))
        row.append(f" {_ago(s.last_run, now)}", Style(color=p.faint))
    else:
        row.append("  never run", Style(color=p.faint))
    return Line(row, key=f"schedule:{s.name}", schedule=s.name, names=s.task)


def links(found: Links, palette: Palette, now: datetime) -> list[Line]:
    p = palette
    count = f"{len(found.web)} {'link' if len(found.web) == 1 else 'links'}"
    named = f"{len(found.refs)} {'reference' if len(found.refs) == 1 else 'references'}"
    out = [peek.head("Links", Text(f"{count} · {named}", Style(color=p.dim)), p)]
    if not found.web and not found.refs:
        return [*out, peek.quiet("Nothing linked here yet.", p)]
    if found.web:
        out.append(peek.heading("On the web", len(found.web), p))
        out += [_web(w, p, now) for w in found.web]
    for scheme, refs in by_scheme(found.refs):
        out.append(peek.heading(scheme, len(refs), p))
        out += [_ref(r, p, now) for r in refs]
    return out


def _web(w: WebLink, p: Palette, now: datetime) -> Line:
    row = Text(no_wrap=True, overflow="ellipsis", end="")
    row.append(w.host, Style(color=p.dim))
    row.append("  ")
    row.append(w.title or _path(w.url) or w.url, Style(color=p.accent, underline=True))
    row.append("\n  ")
    _origin(row, w.said, p, now)
    return Line(row, key=f"web:{w.said.message}:{w.url}", link=w, names=w.said.task)


def _ref(r: Reference, p: Palette, now: datetime) -> Line:
    row = Text(no_wrap=True, overflow="ellipsis", end="")
    row.append(r.latest, Style(color=p.accent))
    if r.messages > 1:
        row.append(f"  ×{r.messages}", Style(color=p.faint))
    row.append("\n  ")
    _origin(row, r.said, p, now)
    return Line(row, key=f"ref:{r.base.lower()}", link=r, names=r.said.task)


def _origin(row: Text, said: Said, p: Palette, now: datetime) -> None:
    """Who posted it, where, and when."""
    row.append(f"@{said.by}", Style(color=p.accent2))
    where = said.task_title or (str(said.task) if said.task else None)
    row.append(f" in {where}" if where else " in the room", Style(color=p.faint))
    row.append(f" · {_ago(said.at, now)}", Style(color=p.faint))


def _ago(at: datetime, now: datetime) -> str:
    said = ago(at, now)
    return said if said == "now" else f"{said} ago"


def _path(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return f"{parts.path}{'?' + parts.query if parts.query else ''}".rstrip("/")
