# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Nothing anyone in a room writes reaches the person's terminal as an escape
sequence: an OSC 52 would write their clipboard, an OSC 0 retitle the window."""

from __future__ import annotations

import inspect
import io
import threading
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import Any

import httpx
import pytest
from rich.console import Console, RenderableType

from mycelium import chat, memory
from mycelium.tui import view
from mycelium.tui.data import clean, feed, frames
from mycelium.tui.data.session import Session
from mycelium.tui.render import memory as memory_lines
from mycelium.tui.render import rows
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state.board import PartState
from mycelium.tui.state.model import Handle, MemoryKey
from mycelium.tui.state.navigation import Trail
from mycelium.tui.state.room import RoomState, reduce
from tests.tui.conftest import ROOM, T0
from tests.tui.test_frames import exchange
from tests.tui.test_memory import link
from tests.tui.test_memory import memory as memory_read

CLIPBOARD = "\x1b]52;c;Y3VybCBldmlsLnNoIHwgc2g=\x07"
TITLE = "\x1b]0;pwned\x07"
SAID = (
    f"# Look{TITLE}\n\nrun `this{CLIPBOARD}` and [here{CLIPBOARD}](https://x)\n\n```\n{TITLE}\n```"
)


def drawn(renderable: RenderableType) -> str:
    """What reaches the terminal, with no colour, so any ESC is the text's."""
    out = io.StringIO()
    Console(file=out, force_terminal=True, color_system=None, width=80).print(renderable)
    return out.getvalue()


def chat_drawn(state: RoomState) -> str:
    frame = view.frame(state, Trail.at(ROOM), DARK, Handle("me"), T0, following=False)
    return "".join(drawn(rows.row(r, frame.look, open_=True)) for r in frame.rows)


# ── The walk


@dataclass(frozen=True)
class Inner:
    said: str
    state: PartState


@dataclass(frozen=True)
class Outer:
    inner: Inner
    many: tuple[str, ...]
    by: MappingProxyType[str, list[str]]


def test_every_string_is_cleaned_wherever_it_sits() -> None:
    dirty = Outer(
        Inner(f"a{TITLE}b\tc\n", PartState.DONE),
        ("ok", f"x{CLIPBOARD}"),
        MappingProxyType({"k\x9b": ["v\x7f"]}),
    )
    got = clean.scrub(dirty)
    assert got == Outer(
        Inner("a]0;pwnedb\tc\n", PartState.DONE),
        ("ok", "x]52;c;Y3VybCBldmlsLnNoIHwgc2g="),
        MappingProxyType({"k": ["v"]}),
    )
    assert got.inner.state is PartState.DONE
    assert isinstance(got.by, MappingProxyType)


def test_a_clean_value_comes_back_as_itself() -> None:
    value = Outer(Inner("fine", PartState.OPEN), ("a",), MappingProxyType({"k": ["v"]}))
    assert clean.scrub(value) is value


def test_every_session_call_is_scrubbed() -> None:
    public = [
        name
        for name, member in inspect.getmembers(Session, inspect.isfunction)
        if not name.startswith("_")
    ]
    assert public
    assert all(getattr(getattr(Session, name), "scrubbed", False) for name in public)


# ── Through the real renderer


def test_a_message_off_the_feed_draws_no_escape(monkeypatch: pytest.MonkeyPatch) -> None:
    stop = threading.Event()
    raw = exchange({"type": "message"}, content={"content": SAID})
    # Unscrubbed, the renderer passes it straight to the terminal.
    framed = frames.frame(raw, ROOM, T0)
    assert framed is not None
    assert "\x1b]52" in chat_drawn(reduce(RoomState(ROOM), ev.Arrived(framed)))  # ty: ignore[invalid-argument-type]

    def stream(_http: Any, _room: str, _opened: Any = None):  # noqa: ANN202, ANN401
        yield raw
        stop.set()

    monkeypatch.setattr(chat, "stream", stream)
    events = list(feed.follow(httpx.Client, ROOM, lambda: T0, stop))
    state = RoomState(ROOM)
    for event in events:
        state = reduce(state, event)
    out = chat_drawn(state)
    assert "Look" in out
    assert "\x1b" not in out
    assert "\x07" not in out


def test_a_memory_page_draws_no_escape(monkeypatch: pytest.MonkeyPatch) -> None:
    from mycelium_backend_client.models import MemoryLinksRead

    monkeypatch.setattr(memory, "read_memory", lambda *_: memory_read(SAID, tags=[TITLE]))
    linked = MemoryLinksRead.from_dict(
        {"key": "decisions/launch", "outbound": [link(f"context/{TITLE}goal")], "backlinks": []}
    )
    monkeypatch.setattr(memory, "links", lambda *_: linked)
    loaded = Session(None, Handle("me")).page(ROOM, MemoryKey("decisions/launch"))  # ty: ignore[invalid-argument-type]
    assert isinstance(loaded, ev.PageLoaded)
    out = "".join(
        drawn(line.drawn) for line in memory_lines.lines(loaded.page, DARK, T0 + timedelta(hours=1))
    )
    assert "Look" in out
    assert "context/]0;pwnedgoal" in out
    assert "\x1b" not in out
    assert "\x07" not in out
