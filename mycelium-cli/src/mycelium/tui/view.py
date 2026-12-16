# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the window shows for a room's state and where the person is.

:func:`frame` is the one step from the state (:mod:`.state`) to what's drawn
(:mod:`.render`): the rows, how they look, the status line and any note or
problem. It touches no widget, so a frame can be checked without a terminal.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from mycelium.tui.render import agents as agent_lines
from mycelium.tui.render import board as board_lines
from mycelium.tui.render import lists as list_lines
from mycelium.tui.render import memory as memory_lines
from mycelium.tui.render import stream as stream_lines
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.peek import Line, quiet
from mycelium.tui.render.rows import Look
from mycelium.tui.render.status import Here
from mycelium.tui.state import timeline
from mycelium.tui.state.board import sections
from mycelium.tui.state.model import Handle, MemberKind, short_id
from mycelium.tui.state.navigation import Peek, ThreadRoute, Trail
from mycelium.tui.state.room import RoomState, Status
from mycelium.tui.state.stream import stream
from mycelium.tui.state.timeline import Row
from mycelium.tui.state.working import Working, working

#: The stream shows the room's newest lines, at most this many.
STREAM_LINES = 300


if TYPE_CHECKING:
    from mycelium.tui.data.panes import Screen


@dataclass(frozen=True)
class Frame:
    rows: list[Row]
    look: Look
    here: Here
    #: A line above the rows: loading, an empty room, how to leave a thread.
    note: str
    problem: str | None
    #: What the last command did, said under the chat.
    told: str | None = None
    #: The open peek's lines, or None when no peek is open.
    peek: list[Line] | None = None
    #: Who is working, here and in other threads.
    working: Working = Working()


def frame(  # noqa: PLR0913 - everything a frame is drawn from
    state: RoomState,
    trail: Trail,
    palette: Palette,
    handle: Handle | None,
    now: datetime,
    *,
    following: bool = True,
    screen: Screen | None = None,
    addresses: Mapping[str, str] | None = None,
) -> Frame:
    """The frame for ``state`` at ``trail``'s end. ``following`` is whether the
    live stream is meant to be up, so a stream that's down says so.
    ``addresses`` is the person's ``[links]``, so a ``scheme:id`` they set
    opens from the chat."""
    route = trail.here
    in_thread = isinstance(route, ThreadRoute)
    if isinstance(route, ThreadRoute):
        rows = timeline.thread_rows(state, route.episode)
        title = state.title(route.episode) or "a thread"
        loading = route.episode not in state.threads_read
    else:
        rows = timeline.room_rows(state)
        title = None
        loading = state.status is Status.LOADING
    look = Look(
        palette,
        now=now,
        people=frozenset(
            {m.handle for m in state.members.values() if m.kind is MemberKind.PERSON}
            | ({handle} if handle else set())
        ),
        threads={
            short: (episode, name.title)
            for episode, name in state.names.items()
            if (short := short_id(episode))
        },
        memory_keys=state.memory_keys,
        addresses=addresses or {},
    )
    here = Here(
        room=state.room,
        thread=title,
        waiting=len(state.waiting) if state.waiting is not None else None,
        live=not following or state.feed_up or state.status is not Status.READY,
        handle=handle,
    )
    note = _note(rows, loading=loading, in_thread=in_thread)
    side = _peek(state, trail, look, handle, now, screen)
    busy = working(
        state.responding(now),
        route.episode if isinstance(route, ThreadRoute) else None,
        lambda e: (state.title(e) or "a thread") if e is not None else f"#{state.room}",
    )
    return Frame(rows, look, here, note, state.problem, state.told, side, busy)


def _peek(  # noqa: PLR0913 - everything a peek is drawn from
    state: RoomState,
    trail: Trail,
    look: Look,
    handle: Handle | None,
    now: datetime,
    screen: Screen | None,
) -> list[Line] | None:
    palette = look.palette
    if trail.peek is Peek.AGENTS and trail.watching is not None:
        return agent_lines.screen(trail.watching, screen, palette)
    if trail.peek is Peek.SCHEDULES:
        if state.schedules is None:
            return [quiet("loading…", palette)]
        return list_lines.schedules(state.schedules, palette, now)
    if trail.peek is Peek.LINKS:
        if state.links is None:
            return [quiet("reading the room's messages…", palette)]
        return list_lines.links(state.links, palette, now)
    if trail.peek is Peek.AGENTS:
        if state.roster is None:
            return [quiet("loading…", palette)]
        return agent_lines.lines(state.roster, palette, handle)
    if trail.peek is Peek.BOARD:
        if state.board is None:
            return [quiet("loading…", palette)]
        waiting = state.waiting or ()
        return board_lines.lines(state.board, sections(state.board, waiting), palette, handle, now)
    if trail.peek is Peek.STREAM:
        return stream_lines.lines(
            stream(state.entries, last=STREAM_LINES),
            palette,
            now,
            title_of=state.title,
            people=look.people,
        )
    if trail.peek is Peek.MEMORY and trail.page is not None:
        page = state.pages.get(trail.page)
        if page is None:
            return [quiet(f"loading {trail.page}…", palette)]
        deeper = len(trail.pages) > 1
        return memory_lines.lines(
            page,
            palette,
            now,
            threads=look.threads,
            memory_keys=look.memory_keys,
            addresses=look.addresses,
            deeper=deeper,
            unfolded=trail.unfolded,
        )
    return None


def _note(rows: list[Row], *, loading: bool, in_thread: bool) -> str:
    if loading and not rows:
        return "loading…"
    if in_thread:
        return "esc goes back to the room"
    return "" if rows else "Nothing said here yet."
