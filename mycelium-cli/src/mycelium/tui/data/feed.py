# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A room's live stream, as events, dialed again whenever it drops.

:func:`follow` reads the hub's stream through ``chat.stream``, the same read
``mycelium room watch`` follows, and yields what each frame means. A dropped
connection is a :class:`~..state.events.FeedChanged` down, then up again once
it's back; the app reads the room again on the way up, so nothing said while
it was down is missed (the reducer drops what it already has).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from mycelium import chat
from mycelium.tui.data import clean, frames
from mycelium.tui.state import events as ev

if TYPE_CHECKING:
    import threading
    from collections.abc import Callable, Iterator
    from datetime import datetime

    from mycelium.tui.state.model import RoomName

#: Seconds before the first redial, and the most it waits between them.
FIRST_WAIT, LONGEST_WAIT = 1.0, 30.0


def follow(
    connect: Callable[[], httpx.Client],
    room: RoomName,
    clock: Callable[[], datetime],
    stop: threading.Event,
) -> Iterator[ev.Event]:
    """Events from ``room``'s stream until ``stop`` is set.

    ``connect`` makes a fresh client for each dial (``client.hub_client`` with
    no timeout, so a quiet room isn't a dropped one).
    """
    wait = FIRST_WAIT
    up = False
    while not stop.is_set():
        try:
            with connect() as http:
                for raw in chat.stream(http, room):
                    if stop.is_set():
                        return
                    if not up:
                        up, wait = True, FIRST_WAIT
                        yield ev.FeedChanged(up=True)
                    if raw is None:
                        continue
                    framed = frames.frame(raw, room, clock())
                    if framed is None:
                        continue
                    event = framed if isinstance(framed, ev.Event) else ev.Arrived(framed)
                    # What anyone in the room wrote, made safe to draw (clean).
                    yield clean.scrub(event)
        except httpx.HTTPError:
            pass
        if up:
            up = False
            yield ev.FeedChanged(up=False)
        if stop.wait(wait):
            return
        wait = min(wait * 2, LONGEST_WAIT)
