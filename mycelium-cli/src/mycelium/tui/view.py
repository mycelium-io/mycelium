# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the window shows for a room's state and where the person is.

:func:`frame` is the one step from the state (:mod:`.state`) to what's drawn
(:mod:`.render`): the rows, how they look, the status line and any note or
problem. It touches no widget, so a frame can be checked without a terminal.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mycelium.tui.render import board as board_lines
from mycelium.tui.render import tokens
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.rows import Look
from mycelium.tui.render.status import Here
from mycelium.tui.state import timeline
from mycelium.tui.state.board import sections
from mycelium.tui.state.model import Handle, MemberKind
from mycelium.tui.state.navigation import Peek, ThreadRoute, Trail
from mycelium.tui.state.room import RoomState, Status
from mycelium.tui.state.timeline import Row


@dataclass(frozen=True)
class Frame:
    rows: list[Row]
    look: Look
    here: Here
    #: A line above the rows: loading, an empty room, how to leave a thread.
    note: str
    problem: str | None
    #: The open peek's lines, or None when no peek is open.
    peek: list[board_lines.Line] | None = None


def frame(  # noqa: PLR0913 - everything a frame is drawn from
    state: RoomState,
    trail: Trail,
    palette: Palette,
    handle: Handle | None,
    now: datetime,
    *,
    following: bool = True,
) -> Frame:
    """The frame for ``state`` at ``trail``'s end. ``following`` is whether the
    live stream is meant to be up, so a stream that's down says so."""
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
        people=frozenset(
            {m.handle for m in state.members.values() if m.kind is MemberKind.PERSON}
            | ({handle} if handle else set())
        ),
        threads={
            short: (episode, name.title)
            for episode, name in state.names.items()
            if (short := tokens.short_id(episode))
        },
    )
    here = Here(
        room=state.room,
        thread=title,
        working=tuple(a.handle for a in state.responding(now)),
        waiting=len(state.board.waiting) if state.board else None,
        live=not following or state.feed_up or state.status is not Status.READY,
        handle=handle,
    )
    note = _note(rows, loading=loading, in_thread=in_thread)
    return Frame(rows, look, here, note, state.problem, _peek(state, trail, palette, handle, now))


def _peek(
    state: RoomState, trail: Trail, palette: Palette, handle: Handle | None, now: datetime
) -> list[board_lines.Line] | None:
    if trail.peek is not Peek.BOARD:
        return None
    if state.board is None:
        quiet = "loading…" if state.status is Status.LOADING else "The hub didn't send the board."
        return [board_lines.Line(quiet, selectable=False)]
    return board_lines.lines(state.board, sections(state.board), palette, handle, now)


def _note(rows: list[Row], *, loading: bool, in_thread: bool) -> str:
    if loading and not rows:
        return "loading…"
    if in_thread:
        return "esc goes back to the room"
    return "" if rows else "Nothing said here yet."
