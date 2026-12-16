# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Find in the room or the thread (``ctrl+x /``): what's asked, the hub's
answer read, what the screen says, and the message opened where it was said."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import httpx

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import found as found_read
from mycelium.tui.data.session import FIND_LIMIT
from mycelium.tui.render.palette import DARK
from mycelium.tui.shots import camera
from mycelium.tui.state import events as ev
from mycelium.tui.state.find import Matches, scoped
from mycelium.tui.state.found import Said
from mycelium.tui.state.model import Episode, Handle, MessageId, RoomSettings
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.ui.screens.find import HINT, FindScreen
from mycelium.tui.ui.screens.query import SETTLE_S
from tests.tui.conftest import ROOM, T0
from tests.tui.conftest import said as message

CAROL = Handle("carol")
THREAD = Episode(f"urn:mycelium:episode:{ROOM}:t1")


def found(ident: str, minutes: int, thread: Episode | None = None) -> Said:
    return Said(
        MessageId(ident),
        CAROL,
        T0 + timedelta(minutes=minutes),
        "the install failed twice",
        thread=thread,
        snippet="…the install failed twice",
    )


# ── What's asked, and the answer read


def test_a_thread_scopes_the_query_the_way_the_apps_thread_view_does() -> None:
    assert scoped(" install ", None) == "install"
    assert scoped("install", THREAD) == f"thread:{THREAD} install"
    assert scoped("", THREAD) == f"thread:{THREAD}"


def test_the_answer_reads_as_its_count_its_clauses_and_its_problems() -> None:
    body = {
        "total": 120,
        "hits": [
            {
                "message": {
                    "id": "m1",
                    "sender_handle": "@carol",
                    "created_at": T0.isoformat(),
                    "content": "the install failed twice",
                },
                "snippet": "…the install failed",
            },
            {"message": {"id": "m2"}},  # no time: not a message to list
        ],
        "scope": {
            "clauses": [
                {"field": "from", "value": "carol", "negate": False},
                {"field": "is", "value": "edited", "negate": True},
            ],
            "problems": ["`colour:` isn't a field"],
        },
    }
    read = found_read.matches(body, "from:carol -is:edited install", ROOM)
    assert read.total == 120
    assert [(s.message, s.by, s.snippet) for s in read.found] == [
        ("m1", "carol", "…the install failed")
    ]
    assert read.scope == ("from:carol", "-is:edited")
    assert read.problems == ("`colour:` isn't a field",)


def test_find_asks_the_rooms_message_search_with_the_threads_clause() -> None:
    asked: list[httpx.QueryParams] = []

    def hub(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params)
        assert request.url.path == f"/api/rooms/{ROOM}/messages/search"
        answer = {"query": "", "hits": [], "total": 0, "scanned": 0, "scope": {}}
        return httpx.Response(200, json=answer)

    session = camera.session("http://hub", httpx.MockTransport(hub))
    assert session.find(ROOM, "install", THREAD) == Matches("install")
    assert asked[0]["q"] == f"thread:{THREAD} install"
    assert asked[0]["limit"] == str(FIND_LIMIT)


# ── In the app


class Finding:
    """A room with one message in the chat and one in a thread, and a find
    that answers with both."""

    handle = Handle("sam")

    def __init__(self) -> None:
        self.asked: list[tuple[str, Episode | None]] = []
        self.chat = message("m-chat", 1, "carol", "the install failed twice")
        self.reply = message("m-reply", 2, "carol", "the install failed twice", episode=THREAD)

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (self.chat,), (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def thread(self, room: Any, episode: Episode) -> ev.ThreadLoaded:  # noqa: ANN401
        return ev.ThreadLoaded(episode, (self.reply,))

    def find(self, room: Any, query: str, thread: Episode | None = None) -> Matches:  # noqa: ANN401
        self.asked.append((query, thread))
        hits = (found("m-reply", 2, THREAD), found("m-chat", 1))
        return Matches(query, total=len(hits), found=hits, scope=(f"thread:{THREAD}",))


async def find(app: MyceliumApp, pilot: Any, query: str) -> FindScreen:  # noqa: ANN401
    await pilot.press("ctrl+x", "slash")
    await pilot.pause()
    screen = app.screen
    assert isinstance(screen, FindScreen)
    await pilot.press(*query)
    await pilot.pause(SETTLE_S + 0.1)
    await app.workers.wait_for_complete()
    await pilot.pause()
    return screen


async def test_an_empty_find_asks_nothing_and_says_what_it_can_find() -> None:
    session = Finding()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        screen = await find(app, pilot, "")
        assert session.asked == []
        assert str(screen.query_one("#said").render()) == HINT


async def test_a_message_found_in_the_chat_gets_the_chats_cursor() -> None:
    session = Finding()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        screen = await find(app, pilot, "install")
        assert session.asked == [("install", None)]
        assert [s.message for s in screen.rows] == ["m-reply", "m-chat"]
        await pilot.press("down", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        timeline = app.window.timeline
        assert app.focused is timeline
        assert timeline.cursor is not None
        assert timeline.views[timeline.cursor].row.id == "m-chat"


async def test_find_in_a_thread_asks_the_thread_and_lands_on_its_reply() -> None:
    session = Finding()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        app.go_to_thread(THREAD)
        await app.workers.wait_for_complete()
        await pilot.pause()
        screen = await find(app, pilot, "install")
        assert session.asked == [("install", THREAD)]
        # The thread's own clause is the screen's, so it isn't shown as the person's.
        assert screen.scope_of(session.find(ROOM, "install", THREAD)) == ()
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.trail.here == ThreadRoute(ROOM, THREAD)
        timeline = app.window.timeline
        assert timeline.cursor is not None
        assert timeline.views[timeline.cursor].row.id == "m-reply"
        # One esc from where it landed goes back as the thread says: to the room.
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.trail.here, ThreadRoute)
        assert app.focused is app.window.composer.draft


async def test_esc_from_a_landed_message_after_moving_only_leaves_the_chat() -> None:
    session = Finding()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        app.go_to_thread(THREAD)
        await app.workers.wait_for_complete()
        await pilot.pause()
        await find(app, pilot, "install")
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        # Moved from where it landed, the cursor is the person's own: esc
        # goes to the draft and the thread stays.
        await pilot.press("up", "escape")
        await pilot.pause()
        assert app.trail.here == ThreadRoute(ROOM, THREAD)
        assert app.focused is app.window.composer.draft


def test_more_than_are_listed_says_so_and_how_to_narrow_it() -> None:
    screen = FindScreen(lambda _q: Matches(""), DARK, where="#acme", now=lambda: T0)
    some = Matches("x", total=120, found=(found("m1", 1),))
    assert screen.summary(some, "x") == (
        "The newest 1 of 120. Add a word or a field to narrow it.",
        False,
    )
    assert screen.summary(Matches("x", problems=("bad",)), "x") == ("bad", True)
    assert screen.summary(Matches("x"), "x") == ("Nothing found.", False)
