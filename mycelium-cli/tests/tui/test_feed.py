# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Stopping the room's live stream: at once, even when the room is quiet,
and with nothing left behind after the connection drops and is dialed again."""

from __future__ import annotations

import socket
import threading
import time
from typing import TYPE_CHECKING

import httpx
import pytest

from mycelium.tui.data import feed
from mycelium.tui.state import events as ev
from tests.tui.conftest import ROOM, T0

if TYPE_CHECKING:
    from collections.abc import Iterator

#: One keep-alive line, as a chunk: what the hub sends every 15 seconds.
PING = b"d\r\nevent: ping\n\n\r\n"
HEADERS = (
    b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\ntransfer-encoding: chunked\r\n\r\n"
)


#: httpx's own transport, as it was before the suite's guard refused it
#: (``tests/conftest.py``, ``_never_a_real_hub``): read at import, before any
#: fixture runs.
REAL_TRANSPORT = httpx.HTTPTransport.handle_request


@pytest.fixture(autouse=True)
def _loopback_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests dial a hub they start on this machine, and nothing else:
    the guard still refuses any other address."""
    refused = httpx.HTTPTransport.handle_request

    def loopback(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        if request.url.host != "127.0.0.1":
            return refused(self, request)
        return REAL_TRANSPORT(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", loopback)


@pytest.fixture
def quiet_hub() -> Iterator[str]:
    """A hub whose stream opens and then says nothing, as a quiet room's does
    between pings."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    held: list[socket.socket] = []

    def serve() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            conn.recv(65536)
            conn.sendall(HEADERS + PING)
            held.append(conn)

    threading.Thread(target=serve, daemon=True).start()
    yield f"http://127.0.0.1:{server.getsockname()[1]}"
    server.close()
    for conn in held:
        conn.close()


def following(
    hub: str, stop: threading.Event, heard: list[ev.Event] | None = None
) -> threading.Thread:
    def run() -> None:
        connect = lambda: httpx.Client(base_url=hub, timeout=None)  # noqa: E731
        for event in feed.follow(connect, ROOM, lambda: T0, stop):
            if heard is not None:
                heard.append(event)

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread


def watchers() -> int:
    return sum(t.name == "feed-hang-up" and t.is_alive() for t in threading.enumerate())


def test_stopping_ends_a_read_waiting_on_a_quiet_room(quiet_hub: str) -> None:
    stop = threading.Event()
    heard: list[ev.Event] = []
    thread = following(quiet_hub, stop, heard)
    time.sleep(0.5)  # up, and waiting on a frame that isn't coming
    assert heard == [ev.FeedChanged(up=True)]
    assert thread.is_alive()
    stopped = time.monotonic()
    stop.set()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert time.monotonic() - stopped < 1
    time.sleep(feed.WATCH_S * 3)
    assert watchers() == 0


def test_a_dropped_connection_leaves_no_watcher_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    """The hub answers and hangs up straight away, again and again: each
    connection's watcher ends with it, not with the whole feed."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()

    def serve() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            conn.recv(65536)
            conn.sendall(HEADERS + b"0\r\n\r\n")
            conn.close()

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(feed, "FIRST_WAIT", 0.05)
    monkeypatch.setattr(feed, "LONGEST_WAIT", 0.05)
    stop = threading.Event()
    thread = following(f"http://127.0.0.1:{server.getsockname()[1]}", stop)
    time.sleep(1)  # many dials, each dropped
    time.sleep(feed.WATCH_S * 3)
    assert watchers() <= 1  # at most the one dial in flight
    stop.set()
    thread.join(timeout=5)
    server.close()
    assert not thread.is_alive()


def test_a_connection_without_a_socket_is_left_as_it_is() -> None:
    feed.hang_up(httpx.Response(200))  # a test transport's: nothing to end, and no error
