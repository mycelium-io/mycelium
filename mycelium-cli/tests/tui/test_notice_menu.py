# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Enter on a status line: a notice opens its pull request, its task's page,
the people it names, and its thread by ``t``, and copies its link by ``c``;
a line the room raised opens whoever raised it and anyone it mentions."""

from __future__ import annotations

from typing import Any

import pytest

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import frames
from mycelium.tui.state import events as ev
from mycelium.tui.state.links import is_web
from mycelium.tui.state.message_menu import Act, Points, Target
from mycelium.tui.state.model import Episode, Handle, MessageId, Notice, Raised, RoomSettings
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.state.notice_menu import (
    notice_actions,
    notice_targets,
    raised_actions,
    raised_targets,
)
from mycelium.tui.ui.screens.message import MessageScreen
from tests.tui.conftest import ROOM, T0, at
from tests.tui.test_frames import exchange

PIN = Episode(f"urn:mycelium:episode:{ROOM}:5e1f0a2b")
PR = "https://github.com/acme/exporter/pull/504"

MERGED = Notice(
    MessageId("n1"),
    at(1),
    "upstream",
    "work/pin-strcase-utils",
    "Pin strcase-utils",
    episode=PIN,
    by=Handle("bo"),
    change="merged",
    ref="acme/exporter#504",
    url=PR,
)
FILED = Notice(
    MessageId("n2"),
    at(2),
    "filed",
    "work/rotate-ci-tokens",
    "Rotate the CI tokens",
    episode=PIN,
    by=Handle("ana"),
    kind="action",
    for_=Handle("bo"),
)
JOINED = Raised(
    MessageId("j1"), at(3), "coordination_join", Handle("cy"), "cy joined: on it, @~ana"
)


def test_a_pull_requests_notice_opens_it_its_task_and_who_moved_it() -> None:
    assert notice_targets(MERGED) == [
        Target(Points.WEB, PR, "acme/exporter#504", "", "pull request"),
        Target(Points.MEMORY, "work/pin-strcase-utils", "Pin strcase-utils", "", "task"),
        Target(Points.MEMBER, "bo", "@bo", "", "member"),
    ]
    assert [(a.act, a.key) for a in notice_actions(MERGED)] == [
        (Act.THREAD, "t"),
        (Act.COPY_LINK, "c"),
    ]


def test_a_filed_notice_names_who_did_it_and_who_its_for_once_each() -> None:
    assert [(t.points, t.value) for t in notice_targets(FILED)] == [
        (Points.MEMORY, "work/rotate-ci-tokens"),
        (Points.MEMBER, "ana"),
        (Points.MEMBER, "bo"),
    ]
    same = Notice(MessageId("n3"), at(2), "claimed", "work/x", by=Handle("bo"), for_=Handle("bo"))
    assert [t.value for t in notice_targets(same)] == ["work/x", "bo"]
    # No thread, no link: nothing to do but go.
    assert notice_actions(same) == []


def test_a_tasks_page_is_offered_wherever_its_kept_but_a_floor_has_none() -> None:
    decision = Notice(MessageId("d"), at(1), "filed", "decisions/release-cooldown", "Cooldown?")
    assert [(t.points, t.value) for t in notice_targets(decision)] == [
        (Points.MEMORY, "decisions/release-cooldown")
    ]
    floor = Notice(MessageId("f"), at(1), "floor", "5e1f0a2b", episode=PIN, by=Handle("hub"))
    assert [t.points for t in notice_targets(floor)] == [Points.MEMBER]


def test_a_raised_line_opens_who_raised_it_and_whom_it_mentions() -> None:
    assert [(t.points, t.value) for t in raised_targets(JOINED)] == [
        (Points.MEMBER, "cy"),
        (Points.MEMBER, "ana"),
    ]
    assert raised_actions(JOINED) == []
    by_hub = Raised(MessageId("j2"), at(3), "coordination_consensus", Handle("system"), "agreed")
    assert raised_targets(by_hub) == []


def test_an_upstream_notice_keeps_its_pull_requests_address() -> None:
    data = {"subkind": "upstream", "key": "work/x", "change": "merged", "ref": "a/b#1", "url": PR}
    got = frames.frame(exchange({"type": "notice", "data": data}), ROOM, T0)
    assert isinstance(got, Notice)
    assert got.url == PR


@pytest.mark.parametrize(
    ("url", "opens"),
    [
        (PR, True),
        ("http://ci.example.com/run/1", True),
        ("HTTPS://GitHub.com/a/b/pull/1", True),
        ("file:///etc/passwd", False),
        ("javascript:alert(1)", False),
        ("https:no-host", False),
        ("ftp://example.com/x", False),
        ("", False),
    ],
)
def test_only_http_and_https_addresses_go_to_the_browser(url: str, opens: bool) -> None:
    assert is_web(url) is opens


class Room:
    handle = Handle("sam")

    def __init__(self, *entries: Any) -> None:  # noqa: ANN401
        self.entries = entries or (MERGED, FILED, JOINED)

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, self.entries, (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def thread(self, room: Any, episode: Any) -> ev.ThreadLoaded:  # noqa: ANN401
        return ev.ThreadLoaded(episode, ())


async def _menu(tui: MyceliumApp, pilot: Any, ups: int) -> MessageScreen:  # noqa: ANN401
    await pilot.pause()
    await pilot.press(*["up"] * ups, "enter")
    await pilot.pause()
    assert isinstance(tui.screen, MessageScreen)
    return tui.screen


async def test_enter_on_a_notice_opens_its_menu_and_each_line_does_its_part(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    tui = MyceliumApp(Room(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    pages: list[str | None] = []
    monkeypatch.setattr(tui, "read_page", pages.append)
    async with tui.run_test(size=(100, 40)) as pilot:
        # The merge is three up: above the filed task and the join.
        menu = await _menu(tui, pilot, 3)
        assert menu.targets == notice_targets(MERGED)
        await pilot.press("enter")
        await pilot.pause()
        assert opened == [PR]
        await _menu(tui, pilot, 0)
        await pilot.press("down", "enter")
        await pilot.pause()
        assert pages == ["work/pin-strcase-utils"]
        await _menu(tui, pilot, 0)
        await pilot.press("c")
        await pilot.pause()
        assert tui.clipboard == PR
        await _menu(tui, pilot, 0)
        await pilot.press("t")
        await pilot.pause()
        assert tui.trail.here == ThreadRoute(ROOM, PIN)


async def test_enter_on_a_raised_line_opens_who_raised_it() -> None:
    tui = MyceliumApp(Room(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with tui.run_test(size=(100, 40)) as pilot:
        menu = await _menu(tui, pilot, 1)
        assert [t.value for t in menu.targets] == ["cy", "ana"]
        assert menu.actions == []


@pytest.mark.parametrize("url", ["file:///etc/passwd", "javascript:alert(1)"])
async def test_a_notice_address_thats_not_http_or_https_opens_nothing(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    opened: list[str] = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    odd = Notice(
        MessageId("n9"), at(1), "upstream", "work/x", "X", change="merged", ref="a/b#1", url=url
    )
    tui = MyceliumApp(Room(odd), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with tui.run_test(size=(100, 40)) as pilot:
        menu = await _menu(tui, pilot, 1)
        assert menu.targets[0].value == url
        await pilot.press("enter")
        await pilot.pause()
        assert opened == []
        assert tui.state.problem is not None
        assert "isn't http or https" in tui.state.problem
