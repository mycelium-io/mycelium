# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The room's chat follows its ``chat-events`` setting for thread messages,
board moves and pull request changes, as the app's does: by default a line for
each thread message, enter on it opening the thread. A setting written while
the room is open is followed from then on."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import reads
from mycelium.tui.state import events as ev
from mycelium.tui.state import timeline
from mycelium.tui.state.model import (
    Episode,
    Handle,
    MemoryKey,
    MessageId,
    RoomSettings,
    Said,
    ThreadMessages,
    ThreadName,
)
from mycelium.tui.state.navigation import ThreadRoute
from mycelium.tui.state.room import RoomState, reduce
from mycelium_backend_client.models import RoomSettingRead
from tests.tui.conftest import ROOM, T0, notice, ping, said

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "chat-events.json").read_text("utf-8")
)
KINDS = {k["id"]: k for g in CONTRACT["groups"] for k in g["kinds"]}

PIN = f"urn:mycelium:episode:{ROOM}:t1"
MENU = f"urn:mycelium:episode:{ROOM}:t2"
# Two messages in the strcase-utils thread, then one in the menu's.
THREAD_TALK = (
    said("m1", 1, "builder", "lockfile first\nthen the rest", episode=PIN),
    said("m2", 2, "reviewer", "looks right", episode=PIN),
    said("m3", 3, "design", "new menu art", episode=MENU),
    ping("p1", 1, PIN, "m1"),
    ping("p2", 2, PIN, "m2"),
    ping("p3", 3, MENU, "m3"),
)


def rows(*entries: Any, settings: RoomSettings | None = None) -> list[timeline.Row]:  # noqa: ANN401
    state = reduce(
        RoomState(ROOM),
        ev.Loaded(ROOM, tuple(entries), (), (), (), settings or RoomSettings()),
    )
    return [r for r in timeline.room_rows(state) if not isinstance(r, timeline.DayRow)]


def pings(drawn: list[timeline.Row]) -> list[tuple[str, str, int]]:
    return [(str(r.id), r.quote, r.count) for r in drawn if isinstance(r, timeline.PingRow)]


def setting(value: Any) -> RoomSettingRead:  # noqa: ANN401
    """The room's ``chat-events`` as the hub hands it back."""
    return RoomSettingRead.from_dict(
        {"id": "chat-events", "kind": "events", "value": value, "source": "room", "hub_value": None}
    )


def test_the_defaults_are_the_contracts() -> None:
    default = RoomSettings()
    threads = KINDS["thread-message"]
    assert default.thread_messages == threads["default"]
    assert sorted(str(t) for t in ThreadMessages) == sorted(threads["values"])
    on = {k for k, kind in KINDS.items() if kind["default"] == "on"}
    assert default.board_moves == {k for k in reads.BOARD_KINDS if k in on}
    assert default.pr_changes == {c for c, k in reads.PR_KINDS.items() if k in on}
    assert set(reads.BOARD_KINDS) == {
        k for k in KINDS if KINDS[k] in CONTRACT["groups"][0]["kinds"]
    }
    assert set(reads.PR_KINDS.values()) == {k["id"] for k in CONTRACT["groups"][2]["kinds"]}
    # A room that set nothing reads as the defaults.
    assert reads.settings([]) == default


def test_each_the_default_gives_every_thread_message_its_own_line() -> None:
    assert pings(rows(*THREAD_TALK)) == [
        ("p1", "lockfile first", 1),
        ("p2", "looks right", 1),
        ("p3", "new menu art", 1),
    ]


def test_latest_folds_a_run_from_one_thread_and_off_shows_none() -> None:
    latest = RoomSettings(thread_messages=ThreadMessages.LATEST)
    assert pings(rows(*THREAD_TALK, settings=latest)) == [
        ("p2", "looks right", 2),
        ("p3", "new menu art", 1),
    ]
    off = RoomSettings(thread_messages=ThreadMessages.OFF)
    drawn = rows(said("a", 0, text="in the room"), *THREAD_TALK, settings=off)
    # The room's own messages still show.
    assert [str(r.id) for r in drawn] == ["a"]


def test_the_pull_request_changes_shown_are_the_rooms_choice() -> None:
    changes = ("opened", "approved", "ci_failed", "ci_passed", "merged", "closed")
    entries = [notice(c, i, "upstream", change=c) for i, c in enumerate(changes)]
    chosen = RoomSettings(pr_changes=frozenset({"approved", "closed"}))
    assert [str(r.id) for r in rows(*entries, settings=chosen)] == ["approved", "closed"]
    assert rows(*entries, settings=RoomSettings(pr_changes=frozenset())) == []


def test_the_hubs_settings_are_read_and_a_value_it_cant_take_keeps_the_default() -> None:
    everything_off = {k: "off" for k in KINDS if k != "thread-message"}
    read = reads.settings(
        [
            setting(
                {**everything_off, "thread-message": "latest", "pr-merged": "on", "claimed": "on"}
            )
        ]
    )
    assert read == RoomSettings(
        board_moves=frozenset({"claimed"}),
        thread_messages=ThreadMessages.LATEST,
        pr_changes=frozenset({"merged"}),
    )
    odd = reads.settings([setting({"thread-message": "sometimes", "pr-merged": "maybe"})])
    assert odd == RoomSettings()
    assert reads.settings([setting(["filed"])]) == RoomSettings()


class Room:
    """A room whose settings can be written while it's open."""

    handle = Handle("sam")

    def __init__(self) -> None:
        self.thread_messages = "each"
        self.read: int = 0

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        names = (
            ThreadName(Episode(PIN), ("work/pin-strcase-utils",), "Pin strcase-utils to 4.1.2"),
            ThreadName(Episode(MENU), ("work/menu",), "Menu"),
        )
        return ev.Loaded(room, THREAD_TALK, (), names, (), RoomSettings(), ())

    def settings(self, room: Any) -> ev.SettingsLoaded:  # noqa: ANN401
        self.read += 1
        return ev.SettingsLoaded(
            room, reads.settings([setting({"thread-message": self.thread_messages})])
        )

    def thread(self, room: Any, episode: Episode) -> ev.ThreadLoaded:  # noqa: ANN401
        return ev.ThreadLoaded(
            episode, tuple(e for e in THREAD_TALK if isinstance(e, Said) and e.episode == episode)
        )

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def skills(self, room: Any) -> list:  # noqa: ANN401
        return []


def drawn_pings(tui: MyceliumApp) -> list[str]:
    return [str(v.row.id) for v in tui.window.timeline.views if isinstance(v.row, timeline.PingRow)]


async def test_a_setting_written_while_the_room_is_open_is_followed() -> None:
    room = Room()
    tui = MyceliumApp(room, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with tui.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        assert drawn_pings(tui) == ["p1", "p2", "p3"]
        # Another memory written reads nothing again.
        tui.heard(ROOM, ev.MemoryChanged(MemoryKey("work/pin-strcase-utils")))
        await tui.workers.wait_for_complete()
        assert room.read == 0
        room.thread_messages = "latest"
        tui.heard(ROOM, ev.MemoryChanged(MemoryKey("settings/chat-events")))
        await tui.workers.wait_for_complete()
        await pilot.pause()
        assert room.read == 1
        assert drawn_pings(tui) == ["p2", "p3"]


async def test_enter_on_a_thread_messages_line_opens_the_thread() -> None:
    tui = MyceliumApp(Room(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with tui.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await pilot.press("up", "up", "enter")
        await pilot.pause()
        assert tui.trail.here == ThreadRoute(ROOM, Episode(PIN))


def test_a_thread_messages_line_is_one_line_with_room_for_what_was_said() -> None:
    from rich.console import Console

    from mycelium.tui.render import rows as drawing
    from mycelium.tui.render.palette import DARK

    line = timeline.PingRow(
        id=MessageId("p"),
        at=T0,
        episode=Episode(PIN),
        title="428: shipping to Canada shows the wrong price for everyone",
        sender=Handle("task-428"),
        quote="Found it: the region came from the IP, not the address",
        count=1,
    )
    console = Console(width=80, color_system=None)
    drawn = console.render_lines(drawing.ping(line, drawing.Look(DARK)), pad=False)
    assert len(drawn) == 1
    text = "".join(s.text for s in drawn[0])
    assert "428: shipping to Canada sho…" in text
    assert "Found it" in text
