# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A room's live stream, as events, dialed again whenever it drops.

:func:`follow` reads the hub's stream through ``chat.stream``, the same read
``mycelium room watch`` follows, and yields what each frame means. A dropped
connection is a :class:`~..state.events.FeedChanged` down, then up again once
it's back; the app reads the room again on the way up, so nothing said while
it was down is missed (the reducer drops what it already has).

Setting ``stop`` ends the read at once, even in a quiet room: a read waits
for the hub's next frame, a ping every 15 seconds (longer on the mock), and
quitting waited on it. Each connection is watched, and hung up as soon as
``stop`` is set (:func:`watch`, :func:`hang_up`): the read ends there.
"""

from __future__ import annotations

import socket
import threading
from functools import partial
from typing import TYPE_CHECKING

import httpx

from mycelium import chat
from mycelium.tui.data import clean, frames
from mycelium.tui.state import events as ev

if TYPE_CHECKING:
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
                ended = threading.Event()
                try:
                    lines = chat.stream(http, room, partial(watch, stop, ended))
                    for raw in lines:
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
                finally:
                    ended.set()
        except (httpx.HTTPError, OSError):
            if stop.is_set():
                return  # hung up: the read ended because it was asked to
        if up:
            up = False
            yield ev.FeedChanged(up=False)
        if stop.wait(wait):
            return
        wait = min(wait * 2, LONGEST_WAIT)


#: How often a connection's watcher looks at whether to hang it up.
WATCH_S = 0.1


def watch(stop: threading.Event, ended: threading.Event, response: httpx.Response) -> None:
    """Hang ``response`` up as soon as ``stop`` is set, from a thread of its
    own that ends with the connection, so a redial leaves none behind. It
    never holds the process open."""

    def watching() -> None:
        while not ended.wait(WATCH_S):
            if stop.is_set():
                hang_up(response)
                return

    threading.Thread(target=watching, name="feed-hang-up", daemon=True).start()


def hang_up(response: httpx.Response) -> None:
    """End a read that's waiting on ``response``'s connection, now.

    Closing the client from another thread doesn't: it waits on the read. A
    socket shut down does, and the read raises at once. A connection with no
    socket to reach (a test's transport) is left as it is."""
    stream = response.extensions.get("network_stream")
    sock = stream.get_extra_info("socket") if stream is not None else None
    if isinstance(sock, socket.socket):
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # already closed: nothing left to end
