# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The rows a view shows, worked out from a :class:`~.room.RoomState`.

The room's chat follows the app's channel (`components/event-stream.tsx`), so
a room reads the same in both:

- **What people said in the room.** A thread's prose stays in its thread.
- **Pings**, as the ``thread-message`` kind of the room's ``chat-events``
  says (``lib/chat-shows.ts``). With ``each``, the default, every message in a
  task's thread has a line quoting its first line, and enter on it opens the
  thread. With ``latest``, a ping followed by another from the same thread
  folds into the later one, which says how many it stands for and quotes the
  newest of their messages that's loaded. With ``off``, none. A ping (or run)
  with nothing loaded to quote draws nothing. A thread started from a message
  draws no pings at all; the line under that message says what's been said
  in it.
- **Every other kind of event the room has on** in its ``chat-events``
  (:mod:`.chat_events`): board moves (by default a task's arrival and its
  finish), pull request changes (by default its opening, its merge and CI
  going red), memories saved (by default a new memory and a file added),
  members joining and leaving (by default joining), and a run starting and
  ending. The verifier's ``check`` notice is never a row, nor a save to a
  board row, a manifest, a run's log or a message's thread.

A thread's own view is its messages, oldest first.

Both say the day above its first row and wherever it changes, as the app's
stream does (:class:`DayRow`): a row's own time is the hour alone, so a
message from months ago doesn't read as today's.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from mycelium.tui.state.chat_events.shown import in_chat, kind_of
from mycelium.tui.state.model import (
    Entry,
    Episode,
    Handle,
    MessageId,
    MessageThread,
    Notice,
    Ping,
    Raised,
    Said,
    Saved,
    ThreadMessages,
)
from mycelium.tui.state.room import RoomState


@dataclass(frozen=True)
class MessageRow:
    said: Said
    #: The thread started from it, if one was.
    thread: MessageThread | None = None
    #: Whether the row above is the same sender's, so its name isn't repeated.
    continued: bool = False

    @property
    def id(self) -> MessageId:
        return self.said.id

    @property
    def at(self) -> datetime:
        return self.said.at


@dataclass(frozen=True)
class PingRow:
    id: MessageId
    at: datetime
    episode: Episode
    title: str | None
    sender: Handle
    quote: str
    #: How many pings this line stands for.
    count: int


@dataclass(frozen=True)
class NoticeRow:
    notice: Notice

    @property
    def id(self) -> MessageId:
        return self.notice.id

    @property
    def at(self) -> datetime:
        return self.notice.at


@dataclass(frozen=True)
class RaisedRow:
    raised: Raised

    @property
    def id(self) -> MessageId:
        return self.raised.id

    @property
    def at(self) -> datetime:
        return self.raised.at


@dataclass(frozen=True)
class SavedRow:
    """A memory saved, as the room's ``chat-events`` shows it: a new memory,
    a new version, a setting changed or a file added."""

    saved: Saved
    #: Which of those it is: its kind (:mod:`.chat_events.kinds`).
    kind: str

    @property
    def id(self) -> MessageId:
        return self.saved.id

    @property
    def at(self) -> datetime:
        return self.saved.at


@dataclass(frozen=True)
class DayRow:
    """The day the rows under it were said, in the person's own zone. A line
    to read, not to stand on: the chat's cursor passes over it."""

    day: date

    @property
    def id(self) -> MessageId:
        return MessageId(f"day:{self.day.isoformat()}")


Row = MessageRow | PingRow | NoticeRow | RaisedRow | SavedRow | DayRow


def day_of(at: datetime) -> date:
    return at.astimezone().date()


def with_days(rows: Sequence[Row]) -> list[Row]:
    """``rows`` with the day above the first and wherever it changes. A row
    after a day line names its sender again."""
    out: list[Row] = []
    day: date | None = None
    for row in rows:
        assert not isinstance(row, DayRow)  # noqa: S101 - only added here
        today = day_of(row.at)
        if today != day:
            day = today
            out.append(DayRow(today))
            if isinstance(row, MessageRow) and row.continued:
                row = replace(row, continued=False)  # noqa: PLW2901 - the row as drawn
        out.append(row)
    return out


def room_rows(state: RoomState) -> list[Row]:
    """The room's chat, oldest first, with its days."""
    return with_days(_room_rows(state))


def _room_rows(state: RoomState) -> list[Row]:
    candidates = [e for e in state.entries if _in_chat(e, state)]
    rows: list[Row] = []
    run: list[Ping] = []
    for i, entry in enumerate(candidates):
        if isinstance(entry, Ping):
            run.append(entry)
            following = candidates[i + 1] if i + 1 < len(candidates) else None
            folds = state.settings.thread_messages is ThreadMessages.LATEST
            if folds and isinstance(following, Ping) and following.episode == entry.episode:
                continue
            row = _ping_row(run, state)
            run = []
            if row is not None:
                rows.append(row)
            continue
        rows.append(_row(entry, state, rows[-1] if rows else None))
    return rows


def thread_rows(state: RoomState, episode: Episode) -> list[Row]:
    """One thread's messages, oldest first, with their days. A thread started
    from a message opens with that message, when it's loaded, so its replies
    read in reply to something."""
    return with_days(_thread_rows(state, episode))


def _thread_rows(state: RoomState, episode: Episode) -> list[Row]:
    rows: list[Row] = []
    started = state.message_threads.get(episode)
    parent = state.said(started.parent) if started else None
    if parent is not None:
        rows.append(MessageRow(parent))
    for entry in state.entries:
        if isinstance(entry, Said) and entry.episode == episode:
            rows.append(_row(entry, state, rows[-1] if rows else None))
    return rows


def _in_chat(entry: Entry, state: RoomState) -> bool:
    if isinstance(entry, Said) and entry.episode is not None:
        return False
    if isinstance(entry, Ping) and entry.episode in state.message_threads:
        return False
    return in_chat(entry, state.settings)


def _row(entry: Entry, state: RoomState, above: Row | None) -> Row:
    if isinstance(entry, Said):
        continued = (
            isinstance(above, MessageRow)
            and above.said.sender == entry.sender
            and above.said.conductor is None
            and entry.conductor is None
        )
        return MessageRow(entry, state.thread_of(entry.id), continued=continued)
    if isinstance(entry, Notice):
        return NoticeRow(entry)
    if isinstance(entry, Saved):
        kind = kind_of(entry)
        assert kind is not None  # noqa: S101 - _in_chat let only a kind through
        return SavedRow(entry, kind)
    assert isinstance(entry, Raised)  # noqa: S101 - pings are folded by the caller
    return RaisedRow(entry)


def _ping_row(run: Sequence[Ping], state: RoomState) -> PingRow | None:
    last = run[-1]
    for ping in reversed(run):
        said = state.said(ping.message) if ping.message else None
        quote = _first_line(said.text) if said else None
        if said is not None and quote:
            return PingRow(
                id=last.id,
                at=last.at,
                episode=last.episode,
                title=state.title(last.episode),
                sender=said.sender,
                quote=quote,
                count=len(run),
            )
    return None


def _first_line(text: str) -> str | None:
    return next((line.strip() for line in text.splitlines() if line.strip()), None)
