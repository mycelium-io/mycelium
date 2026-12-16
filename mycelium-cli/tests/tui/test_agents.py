# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The agents peek: the roster read from the hub, what each row says, how
the rows are grouped, and choosing someone (mention, profile, terminal)."""

from __future__ import annotations

import io
from typing import Any

from rich.console import Console

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import roster as roster_read
from mycelium.tui.data.panes import NOT_HERE, Screen
from mycelium.tui.render import agents as drawn
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state.agents import Agent, Floor, Person, Present, Roster, groups, standing
from mycelium.tui.state.controls import Act, acts, asking
from mycelium.tui.state.model import Episode, Handle, MemoryKey, RoomName, RoomSettings
from mycelium.tui.state.navigation import Peek, Trail
from mycelium.tui.ui.screens.confirm import ConfirmScreen
from mycelium.tui.ui.screens.pick import PickScreen
from mycelium_backend_client.models import RoomMembers, RoomPresenceRead
from tests.tui.conftest import ROOM, T0

ADA, BO, CON = Handle("ada"), Handle("bo"), Handle("conductor")


def members() -> RoomMembers:
    return RoomMembers.from_dict(
        {
            "people": [{"handle": "sam", "joined_at": "2026-12-01T00:00:00Z", "via": "created"}],
            "agents": [{"handle": "@ada", "owner": "sam"}, {"handle": "bo", "owner": "unknown"}],
            "engines": [{"handle": "conductor", "owner": None}],
            "others": [{"handle": "eve", "holds_task": True, "present": False}],
        }
    )


def presence() -> RoomPresenceRead:
    return RoomPresenceRead.from_dict(
        {
            "members": [
                {
                    "handle": "ada",
                    "kind": "herdr",
                    "last_seen": "2026-12-01T00:00:00Z",
                    "status": "blocked",
                },
            ],
            "floors": [
                {
                    "thread": "t1",
                    "episode": "urn:mycelium:episode:acme:t1",
                    "holder": "conductor",
                    "speakers": ["bo"],
                    "key": "work/t1",
                    "title": "Lockfiles",
                }
            ],
            "subscriptions": [],
            "paused": [{"handle": "ada", "by": "sam", "at": "2026-12-01T00:00:00Z"}],
        }
    )


def test_how_someone_joined_is_read_as_text_even_when_new() -> None:
    newer = RoomMembers.from_dict(
        {
            "people": [
                {"handle": "sam", "joined_at": "2026-12-01T00:00:00Z", "via": "created"},
                {"handle": "kit", "joined_at": "2026-12-01T00:00:00Z", "via": "invited"},
            ],
            "agents": [],
            "engines": [],
            "others": [],
        }
    )
    read = roster_read.roster(newer, presence())
    assert [p.via for p in read.people] == ["created", "invited"]


def test_the_roster_is_read_from_both_hub_reads() -> None:
    read = roster_read.roster(members(), presence())
    assert read.agents == (Agent(ADA, Handle("sam")), Agent(BO), Agent(CON, engine=True))
    assert read.present[ADA].status == "blocked"
    assert read.paused == {ADA: Handle("sam")}
    # A floor is found by its holder and by each speaker.
    assert read.floors[CON] is read.floors[BO]
    assert read.floors[BO].name == "Lockfiles"
    assert read.others[0].holds_task
    assert read.people[0].via == "created"


def test_agents_are_grouped_running_first() -> None:
    sorted_ = groups(roster_read.roster(members(), presence()))
    assert [a.handle for a in sorted_.active] == [ADA]
    assert [a.handle for a in sorted_.engines] == [CON]
    assert [a.handle for a in sorted_.idle] == [BO]


def present(**kw: Any) -> Roster:  # noqa: ANN401
    return Roster(agents=(Agent(ADA),), present={ADA: Present(ADA, **kw)})


def test_a_row_says_the_most_pressing_thing() -> None:
    floor = Floor(Episode("e"), CON, (ADA,), "Lockfiles")
    held = Roster(agents=(Agent(ADA),), floors={ADA: floor, CON: floor})
    assert standing(Agent(ADA), held) == "has the floor · Lockfiles"
    assert standing(Agent(CON, engine=True), held) == "holds the floor · Lockfiles"
    assert standing(Agent(CON, engine=True), Roster()) == "engine"
    assert standing(Agent(ADA), present(kind="lease", can_reply=False)) == "can't reply"
    assert standing(Agent(ADA), present(kind="herdr", status="blocked")) == "waiting for input"
    assert standing(Agent(ADA), present(kind="herdr", status="working")) == "working"
    assert standing(Agent(ADA), present(kind="lease")) == "awaiting"
    assert standing(Agent(ADA), Roster(agents=(Agent(ADA),))) is None


def test_a_row_says_who_paused_it_and_what_its_terminal_is_on() -> None:
    roster = Roster(
        agents=(Agent(ADA, Handle("kim")),),
        present={ADA: Present(ADA, "herdr", "working", title="Fixing lockfiles")},
        paused={ADA: Handle("sam")},
    )
    row = next(line for line in drawn.lines(roster, DARK, Handle("sam")) if line.member == ADA)
    text = row.drawn.plain  # ty: ignore[unresolved-attribute]
    assert "working" in text
    assert "paused by @sam" in text
    assert "@kim's" in text
    assert "Fixing lockfiles" in text


def plain(renderable: object) -> str:
    console = Console(width=200, record=True, file=io.StringIO())
    console.print(renderable)
    return console.export_text()


def test_a_terminal_says_where_it_was_read() -> None:
    shown = drawn.screen(ADA, Screen("$ pytest\n3 passed\n"), DARK)
    assert "never sent to the hub" in plain(shown[0].drawn)
    assert shown[-1].drawn.plain == "$ pytest\n3 passed"  # ty: ignore[unresolved-attribute]
    gone = drawn.screen(ADA, Screen(None, NOT_HERE), DARK)
    assert NOT_HERE in gone[-1].drawn.plain  # ty: ignore[unresolved-attribute]


def test_back_from_a_terminal_is_who_is_here() -> None:
    trail = Trail.at(ROOM).toggle(Peek.AGENTS).watch(ADA)
    assert trail.watching == ADA
    back = trail.page_back()
    assert back.peek is Peek.AGENTS
    assert back.watching is None
    assert back.page_back().peek is None
    assert trail.reading(MemoryKey("agents/ada")).watching is None


class Roomful:
    """A session whose room has :func:`members` in it."""

    handle = Handle("sam")

    def __init__(self) -> None:
        self.rosters = 0

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), (), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def roster(self, room: Any) -> ev.RosterLoaded:  # noqa: ANN401
        self.rosters += 1
        return ev.RosterLoaded(room, roster_read.roster(members(), presence()))

    def page(self, room: Any, key: Any) -> ev.Problem:  # noqa: ANN401
        return ev.Problem("no pages here")


class Terminals:
    """Stands in for this machine: only @ada runs here."""

    def __init__(self) -> None:
        self.read: list[tuple[str, str]] = []

    def here(self, room: str, handle: str) -> bool:
        return handle == "ada"

    def screen(self, room: str, handle: str) -> Screen:
        self.read.append((room, handle))
        return Screen("$ make test")


async def opened(app: MyceliumApp, pilot: Any) -> None:  # noqa: ANN401
    await pilot.pause()
    await pilot.press("ctrl+x", "a")
    await app.workers.wait_for_complete()
    await pilot.pause()


async def test_ctrl_x_a_shows_who_is_here() -> None:
    session = Roomful()
    app = MyceliumApp(session, ROOM, clock=lambda: T0, panes=Terminals())  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await opened(app, pilot)
        assert app.trail.peek is Peek.AGENTS
        assert session.rosters == 1
        assert app.state.roster is not None
        members_ = [line.member for line in app.window.peek.lines if line.member]
        assert members_ == [ADA, CON, BO, Handle("sam"), Handle("eve")]


async def test_an_agent_here_can_be_watched_and_left() -> None:
    terminals = Terminals()
    app = MyceliumApp(Roomful(), ROOM, clock=lambda: T0, panes=terminals)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await opened(app, pilot)
        await pilot.press("enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == [
            "mention",
            "profile",
            "watch",
            "resume",
            "stop",
            "unregister",
        ]
        await pilot.press(*"watch", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.trail.watching == ADA
        assert terminals.read == [(ROOM, "ada")]
        assert app.screen_shown == Screen("$ make test")
        await pilot.press("escape")
        await pilot.pause()
        assert app.trail.peek is Peek.AGENTS
        assert app.trail.watching is None


async def test_an_agent_elsewhere_offers_no_terminal() -> None:
    app = MyceliumApp(Roomful(), ROOM, clock=lambda: T0, panes=Terminals())  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await opened(app, pilot)
        await pilot.press("down", "down", "enter")
        await pilot.pause()
        assert isinstance(app.screen, PickScreen)
        assert [c.id for c in app.screen.choices] == ["mention", "profile", "pause", "unregister"]
        await pilot.press("enter")
        await pilot.pause()
        assert app.window.composer.draft.text == "@bo "


# ── Acting on someone


def test_the_owner_may_pause_and_stop_anyone_may_pause_no_owner() -> None:
    sam, kim = Handle("sam"), Handle("kim")
    roster = Roster(
        agents=(Agent(ADA, sam), Agent(BO), Agent(Handle("kit"), kim), Agent(CON, engine=True)),
        people=(Person(sam, "created"),),
        paused={BO: sam},
    )
    assert acts(ADA, roster, sam) == (Act.PAUSE, Act.STOP, Act.UNREGISTER)
    assert acts(BO, roster, sam) == (Act.RESUME, Act.UNREGISTER)
    assert acts(Handle("kit"), roster, sam) == (Act.UNREGISTER,)
    assert acts(ADA, roster, None) == (Act.UNREGISTER,)
    assert acts(CON, roster, sam) == (Act.UNREGISTER,)
    assert acts(sam, roster, sam) == (Act.REMOVE,)
    assert acts(Handle("eve"), roster, sam) == ()
    # An owner is matched without regard to case, as the app and hub match it.
    shouting = Roster(agents=(Agent(ADA, Handle("Sam")),))
    assert acts(ADA, shouting, sam) == (Act.PAUSE, Act.STOP, Act.UNREGISTER)


def test_what_can_not_be_taken_back_asks_first_and_says_what_happens() -> None:
    room = RoomName("acme")
    assert asking(Act.PAUSE, ADA, room) is None
    assert asking(Act.RESUME, ADA, room) is None
    stop = asking(Act.STOP, ADA, room)
    assert stop is not None
    assert stop.says == "Stop @ada to free its memory? Its pane stays, so it can be started again."
    gone = asking(Act.UNREGISTER, ADA, room)
    assert gone is not None
    assert (
        gone.says
        == "This removes @ada from acme. Its notes and logs stay, so it can be registered again."
    )
    assert asking(Act.REMOVE, Handle("sam"), room) is not None


class Owning(Roomful):
    """A room where @sam owns @ada, and every act is recorded, not sent."""

    def __init__(self) -> None:
        super().__init__()
        self.done: list[tuple[str, Act]] = []

    def act(self, room: Any, handle: Handle, act: Act, **_: Any) -> None:  # noqa: ANN401
        self.done.append((handle, act))


async def choosing(app: MyceliumApp, pilot: Any, act: str) -> None:  # noqa: ANN401
    """Open the peek, enter on @ada, and choose ``act``."""
    await opened(app, pilot)
    await pilot.press("enter")
    await pilot.pause()
    await pilot.press(*act, "enter")
    await pilot.pause()


async def test_pause_is_done_when_chosen() -> None:
    session = Owning()
    app = MyceliumApp(session, ROOM, clock=lambda: T0, panes=Terminals())  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        # @ada is paused in members(), so the menu offers resume.
        await choosing(app, pilot, "resume")
        await app.workers.wait_for_complete()
        assert session.done == [(ADA, Act.RESUME)]


async def test_stop_asks_and_no_single_key_does_it() -> None:
    session = Owning()
    app = MyceliumApp(session, ROOM, clock=lambda: T0, panes=Terminals())  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await choosing(app, pilot, "stop")
        assert isinstance(app.screen, ConfirmScreen)
        # Enter on what has the focus is cancel.
        await pilot.press("enter")
        await pilot.pause()
        assert not isinstance(app.screen, ConfirmScreen)
        assert session.done == []
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press(*"stop", "enter")
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert session.done == []
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press(*"stop", "enter")
        await pilot.pause()
        await pilot.press("right", "enter")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert session.done == [(ADA, Act.STOP)]
