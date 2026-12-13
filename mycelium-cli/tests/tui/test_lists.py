# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The schedules and links peeks: what a message links to and names, the
hub's answers read into rows, a schedule's menu, and the peeks in the app."""

from __future__ import annotations

import json
import webbrowser
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import addresses
from mycelium.tui.data import found as found_read
from mycelium.tui.data import lists as read
from mycelium.tui.render import lists as drawn
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state.found import Said
from mycelium.tui.state.links import (
    REF,
    Links,
    Reference,
    WebLink,
    addresses_in,
    href,
    references,
    references_in,
    web_links,
)
from mycelium.tui.state.model import Episode, Handle, MemoryKey, MessageId, RoomSettings
from mycelium.tui.state.navigation import Peek
from mycelium.tui.state.schedules import Schedule, ScheduleAct, acts, asking, until
from mycelium.tui.ui.screens.confirm import ConfirmScreen
from mycelium.tui.ui.screens.pick import PickScreen
from tests.tui.conftest import ROOM, T0

ADA = Handle("ada")


def said(ident: str, minutes: int, text: str, **kw: Any) -> Said:  # noqa: ANN401
    return Said(MessageId(ident), ADA, T0 + timedelta(minutes=minutes), text, **kw)


# ── What a message links to and names (the app's lib/room-links)


def test_a_reference_is_matched_as_the_contract_freezes_it() -> None:
    contract = json.loads(
        (Path(__file__).resolve().parents[3] / "contracts" / "message-search.json").read_text()
    )
    assert REF.pattern == contract["reference"]


def test_addresses_keep_a_markdown_links_text_and_stop_before_punctuation() -> None:
    text = "See [the PR](https://github.com/a/b/pull/1) and https://example.com/x."
    assert addresses_in(text) == [
        ("https://github.com/a/b/pull/1", "the PR"),
        ("https://example.com/x", None),
    ]


def test_references_are_whole_words_with_any_version() -> None:
    # `#` ends one; a path or a dotted word before it makes it part of something else.
    found = references_in("fixes gh:mycelium#12, jira:PAY-7@v2, a/b:c, x.y:z")
    assert found == ["gh:mycelium", "jira:PAY-7@v2"]
    assert references_in("pkg:geumul@0.1.4 then pkg:geumul") == ["pkg:geumul@0.1.4", "pkg:geumul"]


def test_web_links_are_one_row_per_message_and_address_newest_first() -> None:
    rows = web_links(
        [said("m1", 1, "https://www.a.com/x"), said("m2", 5, "https://b.org and https://a.com/x")]
    )
    assert [(r.said.message, r.host) for r in rows] == [
        ("m2", "b.org"),
        ("m2", "a.com"),
        ("m1", "a.com"),
    ]


def test_a_reference_is_one_row_as_last_written_with_how_often() -> None:
    rows = references(
        [said("m1", 1, "pkg:geumul@0.1.3"), said("m2", 5, "PKG:geumul@0.1.4 and pkg:geumul")]
    )
    assert len(rows) == 1
    assert rows[0].latest == "PKG:geumul@0.1.4"
    assert rows[0].messages == 2
    assert rows[0].said.message == "m2"


# ── The hub's answers


def test_a_hit_reads_as_who_said_it_where() -> None:
    hit = {
        "message": {
            "id": "m1",
            "sender_handle": "@ada",
            "created_at": "2026-12-01T10:00:00+00:00",
            "content": "see https://a.com",
        },
        "thread": f"urn:mycelium:episode:{ROOM}:t1",
        "task_key": "work/lockfiles",
        "task_title": "Lockfiles",
    }
    found = found_read.said(hit, ROOM)
    assert found is not None
    assert found.by == ADA
    assert found.thread == Episode(f"urn:mycelium:episode:{ROOM}:t1")
    assert found.task == MemoryKey("work/lockfiles")
    assert found_read.said({"message": {"id": "x"}}, ROOM) is None


def test_a_schedule_reads_as_the_hub_wrote_it() -> None:
    [s] = read.schedules(
        {
            "schedules": [
                {
                    "name": "lease-check",
                    "owner": "builder",
                    "every": "30m",
                    "check": "stale",
                    "state": "paused",
                    "paused_by": "sam",
                    "next_run": "2026-12-01T10:30:00+00:00",
                    "last_result": "quiet",
                }
            ]
        }
    )
    assert s.when == "every 30m"
    assert s.paused_by == Handle("sam")
    assert s.next_run is not None
    assert s.last_run is None


# ── A schedule's menu


def schedule(state: str = "active", **kw: Any) -> Schedule:  # noqa: ANN401
    return Schedule("lease-check", ADA, "30m", None, "stale", state, **kw)


def test_a_schedules_menu_is_the_apps() -> None:
    assert acts(schedule()) == (
        ScheduleAct.RUN,
        ScheduleAct.PAUSE,
        ScheduleAct.RENEW,
        ScheduleAct.DELETE,
    )
    assert acts(schedule("paused"))[1] is ScheduleAct.RESUME
    assert acts(schedule("expired")) == (ScheduleAct.RUN, ScheduleAct.RENEW, ScheduleAct.DELETE)
    assert asking(ScheduleAct.PAUSE, schedule()) is None
    deleting = asking(ScheduleAct.DELETE, schedule())
    assert deleting is not None
    assert deleting.title == 'Delete the schedule "lease-check"?'


def test_the_next_run_reads_as_a_whole_phrase() -> None:
    assert until(T0 - timedelta(minutes=5), T0) == "due now"
    assert until(T0 + timedelta(seconds=30), T0) == "due now"
    assert until(T0 + timedelta(minutes=12), T0) == "due in 12m"
    assert until(T0 + timedelta(hours=3), T0) == "due in 3h"
    later = T0 + timedelta(days=3)
    assert until(later, T0) == f"due {later.astimezone():%a %H:%M}"
    far = T0 + timedelta(days=11)
    assert until(far, T0) == f"due {far.astimezone():%b} {far.astimezone().day}"
    assert until(None, T0) == "not scheduled"


def test_rows_say_whose_it_is_and_what_its_last_run_did() -> None:
    lines = drawn.schedules(
        (schedule(last_run=T0, last_result="woke"),), DARK, T0 + timedelta(hours=2)
    )
    text = lines[1].drawn.plain  # ty: ignore[unresolved-attribute]
    assert "@ada" in text
    assert "every 30m" in text
    assert "last woke the agent 2h ago" in text


# ── The peeks in the app


class Kept:
    """A session with one schedule and one link, recording what's done."""

    handle = Handle("sam")

    def __init__(self) -> None:
        self.done: list[tuple[str, ScheduleAct]] = []
        self.link = WebLink(said("m1", 1, "https://a.com/x"), "https://a.com/x", "a.com")

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def schedules(self, room: Any) -> ev.SchedulesLoaded:  # noqa: ANN401
        return ev.SchedulesLoaded(room, (schedule(),))

    def links(self, room: Any) -> ev.LinksLoaded:  # noqa: ANN401
        return ev.LinksLoaded(room, Links(web=(self.link,)))

    def schedule_act(self, room: Any, name: str, act: ScheduleAct) -> None:  # noqa: ANN401
        self.done.append((name, act))


async def opened(app: MyceliumApp, pilot: Any, key: str) -> None:  # noqa: ANN401
    await pilot.pause()
    await pilot.press("ctrl+x", key)
    await app.workers.wait_for_complete()
    await pilot.pause()


async def test_ctrl_x_c_shows_the_schedules_and_pause_is_done_when_chosen() -> None:
    session = Kept()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await opened(app, pilot, "c")
        assert app.trail.peek is Peek.SCHEDULES
        assert app.state.schedules is not None
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["run", "pause", "renew", "delete", "mention"]
        await pilot.press(*"pause", "enter")
        await app.workers.wait_for_complete()
        assert session.done == [("lease-check", ScheduleAct.PAUSE)]


async def test_deleting_a_schedule_asks_first() -> None:
    session = Kept()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await opened(app, pilot, "c")
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press(*"delete", "enter")
        await pilot.pause()
        assert isinstance(app.screen, ConfirmScreen)
        await pilot.press("enter")
        await pilot.pause()
        assert session.done == []
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press(*"delete", "enter")
        await pilot.pause()
        await pilot.press("right", "enter")
        await app.workers.wait_for_complete()
        assert session.done == [("lease-check", ScheduleAct.DELETE)]


async def test_ctrl_x_l_shows_the_links_and_a_link_can_be_copied() -> None:
    session = Kept()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    copied: list[str] = []
    async with app.run_test() as pilot:
        app.copy_to_clipboard = copied.append  # ty: ignore[invalid-assignment]
        await opened(app, pilot, "l")
        assert app.trail.peek is Peek.LINKS
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["open", "copy", "show"]
        await pilot.press(*"copy", "enter")
        await pilot.pause()
        assert copied == ["https://a.com/x"]


# ── A reference opens where the person's own [links] says


LOCAL = {"tracker": "https://tracker.example.com/issue/{id}", "ftp": "ftp://x/{id}"}


def test_a_reference_opens_at_its_schemes_address_with_the_id_encoded() -> None:
    assert href(LOCAL, "tracker:1229") == "https://tracker.example.com/issue/1229"
    # The whole id, any @version included, as the app's encodeURIComponent.
    assert href(LOCAL, "tracker:PAY-7@v2") == "https://tracker.example.com/issue/PAY-7%40v2"


def test_a_scheme_with_no_entry_or_no_web_address_opens_nothing() -> None:
    assert href(LOCAL, "figma:k2Lx") is None
    assert href(LOCAL, "ftp:1") is None
    assert href({}, "tracker:1") is None


def test_links_are_read_as_the_desktop_reads_them(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text(
        '[links]\ntracker = "https://tracker.example.com/issue/{id}"\n'
        'http = "https://taken.example/{id}"\nbad = "https://no-id.example/"\n'
    )
    assert dict(addresses.local(config)) == {"tracker": "https://tracker.example.com/issue/{id}"}
    assert dict(addresses.local(tmp_path / "missing.toml")) == {}


async def test_a_reference_with_an_entry_can_be_opened(monkeypatch: pytest.MonkeyPatch) -> None:
    session = Kept()
    ref = Reference(said("m2", 2, "tracker:1229"), "tracker", "tracker:1229", "tracker:1229")
    session.links = lambda room: ev.LinksLoaded(room, Links(refs=(ref,)))  # ty: ignore[invalid-assignment]
    app = MyceliumApp(session, ROOM, clock=lambda: T0, addresses=lambda: LOCAL)  # ty: ignore[invalid-argument-type]
    browsed: list[str] = []
    monkeypatch.setattr(webbrowser, "open", browsed.append)
    async with app.run_test() as pilot:
        await opened(app, pilot, "l")
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["open", "copy", "show"]
        await pilot.press(*"open", "enter")
        await pilot.pause()
        assert browsed == ["https://tracker.example.com/issue/1229"]
