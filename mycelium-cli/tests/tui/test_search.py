# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Search everything: what the hub's answer reads as, and where each thing
found takes you."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import reads
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import (
    Episode,
    Handle,
    MemoryKey,
    MessageId,
    RoomName,
    RoomSettings,
    Said,
)
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.state.search import Found, Hit, HitKind
from mycelium.tui.ui.screens.query import SETTLE_S
from mycelium.tui.ui.screens.search import SearchScreen
from mycelium_backend_client.models.search_response import SearchResponse
from tests.tui.conftest import ROOM, T0, said

if TYPE_CHECKING:
    from collections.abc import Callable

SAM = Handle("sam")


def answer(query: str, *results: dict[str, Any], **scope: list[str]) -> SearchResponse:
    return SearchResponse.from_dict(
        {
            "query": query,
            "scope": {"text": "", "rooms": [], "actors": [], "types": [], "kinds": [], **scope},
            "results": list(results),
            "counts": {},
        }
    )


def result(type_: str, ident: str, title: str, subtitle: str | None = None) -> dict[str, Any]:
    return {
        "type": type_,
        "room": ROOM,
        "id": ident,
        "title": title,
        "subtitle": subtitle,
        "score": 1.0,
    }


def test_the_answer_reads_as_its_scope_and_its_hits() -> None:
    found = reads.found(
        answer(
            "memory: @ada #acme lockfile",
            result("memory", "work/lockfiles", "work/lockfiles", "acme · work"),
            result("message", "m1", "first line\nsecond line"),
            rooms=["acme"],
            actors=["ada"],
            types=["memory"],
        )
    )
    assert found.scope == ("#acme", "@ada", "memory:")
    assert found.hits == (
        Hit(HitKind.MEMORY, ROOM, "work/lockfiles", "work/lockfiles", "acme · work"),
        Hit(HitKind.MESSAGE, ROOM, "m1", "first line second line"),
    )


HITS = (
    Hit(HitKind.MEMORY, ROOM, "work/lockfiles", "work/lockfiles"),
    Hit(HitKind.AGENT, ROOM, "ada", "ada"),
    Hit(HitKind.MESSAGE, ROOM, "in-thread", "a reply"),
    Hit(HitKind.MESSAGE, ROOM, "in-chat", "said in the room"),
    Hit(HitKind.EPISODE, ROOM, "e1", "a flow run"),
)


class Searching:
    """A session whose search finds :data:`HITS`, and says what it was asked."""

    def __init__(self) -> None:
        self.handle = SAM
        self.asked: list[str] = []

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        chat = (said("in-chat", 1, "said in the room"),)
        return ev.Loaded(room, chat, (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def skills(self, room: Any) -> list[Any]:  # noqa: ANN401
        # A `/` in the draft lists the room's skills: this room has none.
        return []

    def search(self, query: str) -> Found:
        self.asked.append(query)
        hits = tuple(h for h in HITS if query.lower() in h.title.lower())
        return Found(query, ("memory:",) if query.startswith("memory:") else (), hits)

    def message(self, room: Any, message_id: str) -> Said | None:  # noqa: ANN401
        episode = Episode("e-thread") if message_id == "in-thread" else None
        return Said(MessageId(message_id), SAM, T0, "x", episode=episode)

    def page(self, room: Any, key: Any) -> ev.Problem:  # noqa: ANN401
        return ev.Problem("no pages here")

    def thread(self, room: Any, episode: Any) -> ev.Problem:  # noqa: ANN401
        return ev.Problem("not here")


async def searching(app: MyceliumApp, pilot: Any, typed: str = "") -> SearchScreen:  # noqa: ANN401
    await pilot.press("ctrl+f", *typed)
    await pilot.pause(SETTLE_S + 0.1)
    await app.workers.wait_for_complete()
    await pilot.pause()
    assert isinstance(app.screen, SearchScreen)
    return app.screen


async def test_ctrl_f_searches_and_typing_asks_again() -> None:
    session = Searching()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        screen = await searching(app, pilot, "ada")
        assert screen.answered_for == "ada"
        assert session.asked[0] == ""
        assert session.asked[-1] == "ada"
        assert screen.hits == (HITS[1],)


async def test_slash_is_left_to_the_draft() -> None:
    # `/` at the start of a message is kept for commands, as in the app.
    app = MyceliumApp(Searching(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await pilot.press("slash")
        await pilot.pause()
        assert not isinstance(app.screen, SearchScreen)
        assert app.window.composer.draft.text == "/"


async def chosen(typed: str, check: Callable[[MyceliumApp], None]) -> None:
    """Search for ``typed``, choose the first thing found, then ``check``."""
    app = MyceliumApp(Searching(), RoomName(ROOM), clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        await searching(app, pilot, typed)
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()
        check(app)


async def test_a_memory_opens_its_page() -> None:
    def check(app: MyceliumApp) -> None:
        assert app.trail.page == MemoryKey("work/lockfiles")

    await chosen("lockfiles", check)


async def test_a_member_is_mentioned_in_the_draft() -> None:
    def check(app: MyceliumApp) -> None:
        assert app.window.composer.draft.text == "@ada "

    await chosen("ada", check)


async def test_a_reply_opens_its_thread() -> None:
    def check(app: MyceliumApp) -> None:
        assert app.trail.here == ThreadRoute(ROOM, Episode("e-thread"))

    await chosen("reply", check)


async def test_a_message_in_the_room_puts_the_cursor_on_it() -> None:
    def check(app: MyceliumApp) -> None:
        timeline = app.window.timeline
        assert timeline.cursor is not None
        assert timeline.views[timeline.cursor].row.id == "in-chat"
        assert app.landing is None

    await chosen("said in", check)


async def test_a_flow_run_says_where_it_opens_and_stays() -> None:
    def check(app: MyceliumApp) -> None:
        assert isinstance(app.screen, SearchScreen)

    await chosen("flow", check)
