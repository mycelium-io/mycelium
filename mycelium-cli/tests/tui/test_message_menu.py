# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Enter on a message: what it points at, in the order its text names them,
each lit in the message while it's chosen, then what can be done with it,
each by its letter. A reply and a quote go into the draft as the app writes
them; a thread and a task are made on the hub, then opened."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

import httpx
from rich.console import Console

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data.commands import Commands
from mycelium.tui.render.markdown import Context, render
from mycelium.tui.render.palette import DARK
from mycelium.tui.shots import camera
from mycelium.tui.state import events as ev
from mycelium.tui.state.message_menu import Act, Points, actions, targets
from mycelium.tui.state.model import Episode, Handle, RoomSettings
from mycelium.tui.ui.screens.message import MessageScreen
from tests.tui.conftest import ROOM, T0, said

if TYPE_CHECKING:
    import pytest

LINKS = (
    "see [the plan](https://docs.example.com/plan) and https://ci.example.com/run/7 "
    "for tracker:1229, then [[context/rollout|the rollout]] with @builder and @here. "
    "`tracker:99` and @!builder again"
)
#: The person's ``[links]``: ``tracker:1229`` is a reference only because it names one.
TRACKER = {"tracker": "https://tracker.example.com/issue/{id}"}
LONG = "\n".join(f"line {n}" for n in range(30))


class Room:
    """A room with a message full of links, a long one, and a plain one."""

    handle = Handle("sam")

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        entries = (
            said("a", 1, "ana", LINKS),
            said("b", 2, "bo", LONG),
            said("c", 3, "cy", "ship it @~ana"),
        )
        return ev.Loaded(room, entries, (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def skills(self, room: Any) -> list:  # noqa: ANN401
        return []


class Hub:
    """A hub that records what it's sent and makes threads and tasks."""

    def __init__(self) -> None:
        self.sent: list[tuple[str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.sent.append((request.url.path, body))
        at = T0.isoformat()
        key = "work/ship-it"
        return httpx.Response(
            201,
            json={
                "id": "0b6e1b0c-6f0e-4c64-9a4a-2f0d6f1d7a11",
                "room_name": ROOM,
                "key": key,
                "value": "",
                "created_by": "sam",
                "version": 1,
                "created_at": at,
                "updated_at": at,
                "episode": f"urn:mycelium:episode:{ROOM}:5e1f0a2b",
            },
        )


def app() -> MyceliumApp:
    return MyceliumApp(Room(), ROOM, clock=lambda: T0, addresses=lambda: TRACKER)  # ty: ignore[invalid-argument-type]


async def menu_on(tui: MyceliumApp, pilot: Any, ups: int) -> MessageScreen:  # noqa: ANN401
    """The menu of the message ``ups`` up from the draft."""
    await pilot.pause()
    await pilot.press(*["up"] * ups, "enter")
    await pilot.pause()
    assert isinstance(tui.screen, MessageScreen)
    return tui.screen


def test_targets_come_in_the_order_the_text_names_them_each_once() -> None:
    found = targets(LINKS, addresses=TRACKER)
    assert [(t.points, t.value) for t in found] == [
        (Points.WEB, "https://docs.example.com/plan"),
        (Points.WEB, "https://ci.example.com/run/7"),
        (Points.REF, "tracker:1229"),
        (Points.MEMORY, "context/rollout"),
        # @here asks everyone and is nobody's menu; code isn't scanned for
        # references; the second @builder is the first one again.
        (Points.MEMBER, "builder"),
    ]
    # Each says the words the message draws for it, to light them there.
    assert [t.lit for t in found] == [
        "the plan",
        "https://ci.example.com/run/7",
        "tracker:1229",
        "the rollout",
        "@builder",
    ]
    assert found[0].detail == "docs.example.com"


def test_a_scheme_the_person_hasnt_set_is_no_reference() -> None:
    assert Points.REF not in {t.points for t in targets(LINKS)}


def test_nothing_in_code_is_offered_as_the_chat_links_nothing_there() -> None:
    text = (
        "`curl https://x.example.com/a`\n```\nsee https://y.example.com\n```\nhttps://z.example.com"
    )
    assert [t.value for t in targets(text)] == ["https://z.example.com"]
    # Code in a link's own words is still its words, drawn without backticks.
    (link,) = targets("[run `make`](https://ci.example.com)")
    assert (link.value, link.lit) == ("https://ci.example.com", "run make")


def test_a_threads_short_id_opens_its_thread() -> None:
    episode = f"urn:mycelium:episode:{ROOM}:5e1f0a2b"
    (found,) = targets("as in 5e1f0a2b", {"5e1f0a2b": (episode, "Retry captures")})
    assert (found.points, found.value, found.label, found.lit) == (
        Points.THREAD,
        episode,
        "Retry captures",
        "5e1f0a2b",
    )


def test_what_can_be_done_depends_on_the_message_and_the_reader() -> None:
    def acts(**kw: Any) -> list[Act]:  # noqa: ANN401
        return [a.act for a in actions(**kw)]

    writer = {"can_write": True, "in_channel": True}
    assert acts(folded=None, thread=False, **writer) == [
        Act.START_THREAD,
        Act.REPLY,
        Act.QUOTE,
        Act.TASK,
        Act.COPY,
        Act.COPY_SENDER,
    ]
    assert acts(folded=True, thread=True, **writer)[:2] == [Act.UNFOLD, Act.THREAD]
    assert acts(folded=False, thread=False, **writer)[0] == Act.FOLD
    # The hub starts threads and tasks only from the room's channel.
    assert acts(folded=None, thread=False, can_write=True, in_channel=False) == [
        Act.REPLY,
        Act.QUOTE,
        Act.COPY,
        Act.COPY_SENDER,
    ]
    # A reader with no handle opens and copies, and writes nothing.
    assert acts(folded=None, thread=True, can_write=False, in_channel=True) == [
        Act.THREAD,
        Act.COPY,
        Act.COPY_SENDER,
    ]


def test_lit_words_are_drawn_reversed_where_the_message_draws_them() -> None:
    drawn = render("see [the plan](https://x.io) now", Context(DARK, lit="the plan"))
    console = Console(width=60, color_system="truecolor")
    lines = console.render_lines(drawn, console.options.update_width(60))
    reversed_ = "".join(s.text for s in lines[0] if s.style and s.style.reverse)
    assert reversed_ == "the plan"
    unlit = console.render_lines(render("see [the plan](https://x.io) now", Context(DARK)))
    assert not any(s.style and s.style.reverse for s in unlit[0])


async def test_enter_opens_the_menu_and_moving_lights_each_target_in_place() -> None:
    tui = app()
    async with tui.run_test(size=(100, 40)) as pilot:
        screen = await menu_on(tui, pilot, 3)
        timeline = tui.window.timeline
        lit = {str(v.row.id): v.lit for v in timeline.views if hasattr(v.row, "id")}
        assert lit["a"] == "the plan"
        assert lit["c"] is None
        await pilot.press("tab")
        assert next(v.lit for v in timeline.views if str(v.row.id) == "a") == (
            "https://ci.example.com/run/7"
        )
        assert screen.targets[1].lit == "https://ci.example.com/run/7"
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(tui.screen, MessageScreen)
        assert all(v.lit is None for v in timeline.views)
        assert timeline.has_focus


async def test_enter_on_a_target_goes_where_it_points(monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    tui = app()
    pages: list[str | None] = []
    monkeypatch.setattr(tui, "read_page", pages.append)
    async with tui.run_test(size=(100, 40)) as pilot:
        await menu_on(tui, pilot, 3)
        await pilot.press("enter")
        await pilot.pause()
        assert opened == ["https://docs.example.com/plan"]
        await menu_on(tui, pilot, 0)
        await pilot.press("down", "down", "down", "enter")
        await pilot.pause()
        assert pages == ["context/rollout"]


async def test_reply_and_quote_go_into_the_draft_as_the_app_writes_them() -> None:
    tui = app()
    async with tui.run_test(size=(100, 40)) as pilot:
        await menu_on(tui, pilot, 1)
        await pilot.press("r")
        await pilot.pause()
        draft = tui.window.composer.draft
        assert draft.has_focus
        assert draft.text == "@cy "
        await pilot.press("up")
        await menu_on(tui, pilot, 0)
        await pilot.press("q")
        await pilot.pause()
        assert draft.text == "@cy \n\n> @~cy: ship it @~ana\n\n"


async def test_copy_takes_the_text_or_the_sender(monkeypatch: pytest.MonkeyPatch) -> None:
    tui = app()
    copied: list[str] = []
    monkeypatch.setattr(tui, "copy_to_clipboard", copied.append)
    async with tui.run_test(size=(100, 40)) as pilot:
        await menu_on(tui, pilot, 1)
        await pilot.press("c")
        await menu_on(tui, pilot, 0)
        await pilot.press("s")
        await pilot.pause()
        assert copied == ["ship it @~ana", "@cy"]


async def test_a_long_message_unfolds_from_its_menu_and_folds_back() -> None:
    tui = app()
    async with tui.run_test(size=(100, 40)) as pilot:
        screen = await menu_on(tui, pilot, 2)
        assert screen.actions[0].act is Act.UNFOLD
        await pilot.press("o")
        await pilot.pause()
        timeline = tui.window.timeline
        assert next(v.open for v in timeline.views if str(v.row.id) == "b")
        screen = await menu_on(tui, pilot, 0)
        assert screen.actions[0].act is Act.FOLD
        await pilot.press("o")
        await pilot.pause()
        assert not next(v.open for v in timeline.views if str(v.row.id) == "b")
        # A short message has nothing to fold.
        await pilot.press("down")
        screen = await menu_on(tui, pilot, 0)
        assert Act.UNFOLD not in [a.act for a in screen.actions]


async def test_a_thread_or_a_task_is_made_on_the_hub_then_opened(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub = Hub()
    tui = app()
    tui.commands = Commands(
        camera.client("http://hub", httpx.MockTransport(hub)), Handle("sam"), here=lambda: None
    )
    went: list[Episode] = []
    monkeypatch.setattr(tui, "go_to_thread", went.append)
    async with tui.run_test(size=(100, 40)) as pilot:
        await menu_on(tui, pilot, 1)
        await pilot.press("t")
        await tui.workers.wait_for_complete()
        await pilot.pause()
        await menu_on(tui, pilot, 0)
        await pilot.press("k")
        await tui.workers.wait_for_complete()
        await pilot.pause()
    assert hub.sent == [
        (f"/api/rooms/{ROOM}/threads", {"from": "c", "handle": "sam"}),
        (
            f"/api/rooms/{ROOM}/tasks",
            {
                "title": "ship it ana",
                "handle": "sam",
                "content": "> ship it @~ana\n\nFrom a message by @~cy in the channel.\n",
            },
        ),
    ]
    assert went == [Episode(f"urn:mycelium:episode:{ROOM}:5e1f0a2b")] * 2


async def test_a_refused_thread_is_said_and_nothing_opens(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(409, json={"detail": "it has a thread already"})

    tui = app()
    tui.commands = Commands(
        camera.client("http://hub", httpx.MockTransport(refuse)), Handle("sam"), here=lambda: None
    )
    went: list[Episode] = []
    monkeypatch.setattr(tui, "go_to_thread", went.append)
    async with tui.run_test(size=(100, 40)) as pilot:
        await menu_on(tui, pilot, 1)
        await pilot.press("t")
        await tui.workers.wait_for_complete()
        await pilot.pause()
        assert went == []
        assert tui.state.problem == "Couldn't start the thread: it has a thread already"
