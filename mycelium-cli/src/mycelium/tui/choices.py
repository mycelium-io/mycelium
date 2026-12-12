# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What each picker lists, from what the TUI holds: plain values in,
:class:`~.state.pick.Choice` out, the same way for every list.

The palette lists the commands (:func:`commands`); behind it, each picker
lists one kind of thing, and what choosing one does is the picker's own
(:mod:`.pickers`): a room is switched to, a memory's page opened, a task's
thread opened, and a file or a person put into the draft.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime

from mycelium.tui import keymap
from mycelium.tui.render.board import STANDING
from mycelium.tui.render.when import ago
from mycelium.tui.state.board import Board, Part
from mycelium.tui.state.memory import Listing, Upload
from mycelium.tui.state.model import Handle, Member, MemberKind, RoomListing, RoomName
from mycelium.tui.state.pick import Choice


def commands() -> list[Choice]:
    """Every command, by name, with its key: the palette teaches the keys."""
    return [Choice(action, named, key) for named, key, action in keymap.commands()]


def room_choices(
    listed: list[RoomListing], here: RoomName, now: datetime | None = None
) -> list[Choice]:
    """The rooms the room picker lists, in the order given (the one active
    last first), saying which is private, which is this one, and, given
    ``now``, how long ago each was active."""
    return [Choice(room.name, room.name, _room_detail(room, here, now)) for room in listed]


def _room_detail(room: RoomListing, here: RoomName, now: datetime | None) -> str:
    words = [w for w, on in (("private", room.private), ("here", room.name == here)) if on]
    if now is not None and room.active_at is not None:
        words.append(ago(room.active_at, now))
    return "  ".join(words)


def memory_choices(listed: list[Listing]) -> list[Choice]:
    """The memories the memory picker lists: each by its title, with its key."""
    return [Choice(m.key, m.title, m.key if m.title != m.key else "") for m in listed]


def thread_choices(board: Board) -> list[Choice]:
    """Every task on the board that has a thread, the one that moved last
    first, saying how it stands."""
    parts = {p.key: p for p in _parts(board) if p.episode is not None}
    newest = sorted(parts.values(), key=_moved, reverse=True)
    return [Choice(str(p.episode), p.title, STANDING[p.state]) for p in newest]


def file_choices(listed: list[Upload]) -> list[Choice]:
    """The room's files by name, saying what each is and who put it there."""
    return [
        Choice(u.key, u.filename, "  ".join(w for w in (u.kind, size(u.size), _at(u.by)) if w))
        for u in listed
    ]


def people_choices(members: Mapping[Handle, Member], you: Handle | None) -> list[Choice]:
    """Everyone in the room but you, people first, then agents and engines,
    each by handle; an agent says whose it is."""
    order = {MemberKind.PERSON: 0, MemberKind.AGENT: 1, MemberKind.ENGINE: 2}
    listed = sorted(
        (m for m in members.values() if m.handle != you),
        key=lambda m: (order.get(m.kind, 3), m.handle),
    )
    return [Choice(m.handle, f"@{m.handle}", _whose(m)) for m in listed]


def size(n: int) -> str:
    """``812 B``, ``4.2 KB``, ``1.3 MB``."""
    if n < 1000:  # noqa: PLR2004 - a kilobyte
        return f"{n} B"
    scaled = float(n)
    for unit in ("KB", "MB", "GB"):
        scaled /= 1000
        if scaled < 1000 or unit == "GB":  # noqa: PLR2004
            return f"{scaled:.1f} {unit}"
    return ""


def _parts(board: Board) -> Iterable[Part]:
    for epic in board.epics:
        yield epic.part
        yield from epic.path
    yield from board.tasks


def _moved(part: Part) -> datetime:
    return part.updated_at or datetime.min.replace(tzinfo=UTC)


def _at(handle: Handle | None) -> str:
    return f"@{handle}" if handle else ""


def _whose(member: Member) -> str:
    if member.kind is MemberKind.AGENT and member.owner:
        return f"agent · @{member.owner}'s"
    return "" if member.kind is MemberKind.PERSON else str(member.kind)
