# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The TUI's tests need Textual, which comes with the ``tui`` extra (and the
dev group). Without it they're skipped, as the TUI is."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("textual")

from mycelium.tui.state.model import (  # noqa: E402 - after the skip
    Episode,
    Handle,
    MessageId,
    Notice,
    Ping,
    RoomName,
    Said,
)
from mycelium.tui.state.room import RoomState  # noqa: E402 - after the skip

ROOM = RoomName("acme")
T0 = datetime(2026, 8, 28, 12, 0, tzinfo=UTC)


def at(minutes: int) -> datetime:
    return T0 + timedelta(minutes=minutes)


def said(
    ident: str, minutes: int, sender: str = "ana", text: str = "hi", episode: str | None = None
) -> Said:
    return Said(
        MessageId(ident), Handle(sender), at(minutes), text, Episode(episode) if episode else None
    )


def ping(ident: str, minutes: int, episode: str, message: str | None) -> Ping:
    return Ping(
        MessageId(ident),
        at(minutes),
        Episode(episode),
        Handle("bo"),
        MessageId(message) if message else None,
    )


def notice(ident: str, minutes: int, subkind: str, change: str | None = None) -> Notice:
    return Notice(MessageId(ident), at(minutes), subkind, "work/x", "X", change=change)


def the(state: RoomState, ident: str) -> Said:
    """The message ``ident`` in ``state``, which the test put there."""
    found = state.said(MessageId(ident))
    assert found is not None, ident
    return found
