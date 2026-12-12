# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A message the room's message search found (``GET /rooms/{room}/messages/search``):
who said it, when, where, and its text. The links peek and find both read
these (:mod:`.links`, :mod:`.find`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mycelium.tui.state.model import Episode, Handle, MemoryKey, MessageId


@dataclass(frozen=True)
class Said:
    message: MessageId
    by: Handle
    at: datetime
    text: str
    #: The thread it was said in; None in the channel.
    thread: Episode | None = None
    task: MemoryKey | None = None
    task_title: str | None = None
    #: The hub's one-line window of it, around the first word asked for.
    snippet: str = ""
