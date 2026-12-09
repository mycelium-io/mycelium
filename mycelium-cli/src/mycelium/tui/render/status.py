# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The line across the top of the window: where you are and what the room is doing."""

from __future__ import annotations

from dataclasses import dataclass

from rich.text import Text

from mycelium.tui.render.palette import Palette
from mycelium.tui.state.model import Handle, RoomName


@dataclass(frozen=True)
class Here:
    room: RoomName
    #: The open thread's title, or "a thread" when it has none; None in the room.
    thread: str | None
    #: Who is working right now.
    working: tuple[Handle, ...] = ()
    #: How many things wait on the person, when the hub says.
    waiting: int | None = None
    #: False while the live stream is dialing again.
    live: bool = True
    #: Who the person writes as; None is read-only.
    handle: Handle | None = None


def line(here: Here, p: Palette) -> Text:
    out = Text()
    out.append("m ", style=f"bold {p.accent}")
    out.append(here.room, style=f"bold {p.fg}")
    if here.thread is not None:
        out.append("  ›  ", style=p.faint)
        out.append(here.thread, style=f"bold {p.fg}")
    if here.working:
        out.append("   ● ", style=p.green)
        out.append(f"{', '.join(f'@{h}' for h in here.working)} working", style=p.dim)
    if here.waiting:
        out.append(f"   {here.waiting} waiting on you", style=p.yellow)
    if not here.live:
        out.append("   ○ reconnecting", style=p.yellow)
    if here.handle is None:
        out.append("   read-only: start it with --as <handle> to write", style=p.yellow)
    out.no_wrap = True
    out.overflow = "ellipsis"
    return out
