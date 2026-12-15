# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Unregistering an agent one of the person's machines runs: which machines
are theirs, the question's "Also stop it on <machine>", and the stop sent
before the agent is unregistered, as the app's dialog does it."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
from textual.widgets import Checkbox

from mycelium.tui.app import MyceliumApp
from mycelium.tui.data import machines
from mycelium.tui.shots import camera
from mycelium.tui.state import events as ev
from mycelium.tui.state.agents import Machine
from mycelium.tui.state.controls import Act, asking
from mycelium.tui.state.model import Handle, RoomName
from mycelium.tui.ui.screens.confirm import ConfirmScreen
from mycelium_backend_client.models import AgentRead, RunnerRead
from tests.tui.conftest import ROOM, T0
from tests.tui.test_agents import ADA, Owning, choosing

SAM = Handle("sam")
STUDIO = Machine("studio-1a2b", "Sam's studio")


def runner(ident: str, label: str = "", owner: str | None = None) -> RunnerRead:
    return RunnerRead.from_dict(
        {
            "id": ident,
            "label": label,
            "owner": owner,
            "connected": True,
            "last_seen": T0.isoformat(),
            "started_at": T0.isoformat(),
        }
    )


def agent(handle: str, runner_id: str | None) -> AgentRead:
    return AgentRead.from_dict({"handle": handle, "adapter": "claude_code", "runner": runner_id})


# ── Which machines are the person's


def test_this_computers_runner_is_read_and_nothing_is_made(tmp_path: Path) -> None:
    path = tmp_path / ".mycelium" / "runner" / "id"
    assert machines.here(path) is None
    assert not (tmp_path / ".mycelium").exists()
    path.parent.mkdir(parents=True)
    path.write_text("studio-1a2b\n")
    assert machines.here(path) == "studio-1a2b"


def test_a_runner_is_mine_when_its_this_computer_or_i_own_it() -> None:
    runners = [
        runner("here-1", "This mac"),
        runner("owned-2", "", owner="@Sam"),
        runner("theirs-3", "Eve's laptop", owner="eve"),
    ]
    assert machines.mine(runners, here="here-1", me=SAM) == {
        "here-1": "This mac",
        "owned-2": "owned-2",
    }
    # Without a handle or this computer's runner, nothing is the person's.
    assert machines.mine(runners, here=None, me=None) == {}


def test_only_agents_on_my_machines_name_one() -> None:
    mine = {"here-1": "This mac"}
    listed = [agent("ada", "here-1"), agent("eve-bot", "theirs-3"), agent("cal", None)]
    assert dict(machines.running(listed, mine)) == {ADA: Machine("here-1", "This mac")}


def test_the_question_offers_the_stop_only_with_a_machine() -> None:
    room = RoomName("acme")
    plain = asking(Act.UNREGISTER, ADA, room)
    assert plain is not None
    assert plain.also is None
    with_box = asking(Act.UNREGISTER, ADA, room, STUDIO)
    assert with_box is not None
    assert with_box.also == "Also stop it on Sam's studio"
    # Stopping or removing never offers it.
    stop = asking(Act.STOP, ADA, room, STUDIO)
    assert stop is not None
    assert stop.also is None


# ── What's sent


def hub(stop_status: int, sent: list[str]) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(f"{request.method} {request.url.path}")
        if request.url.path.endswith("/stop"):
            if stop_status != 201:  # noqa: PLR2004
                return httpx.Response(stop_status, json={"detail": "Sam's studio isn't connected"})
            at = T0.isoformat()
            job = {
                "id": "j1",
                "runner": STUDIO.id,
                "kind": "stop",
                "created_at": at,
                "updated_at": at,
            }
            return httpx.Response(201, json=job)
        return httpx.Response(204)

    return httpx.MockTransport(answer)


def test_unregistering_with_the_box_stops_it_first() -> None:
    sent: list[str] = []
    session = camera.session("http://hub", hub(201, sent))
    assert session.act(ROOM, ADA, Act.UNREGISTER, stop_on=STUDIO) is None
    assert sent[0] == f"POST /api/runners/{STUDIO.id}/agents/{ROOM}/ada/stop"
    assert sent[1].startswith(f"DELETE /api/rooms/{ROOM}/memory/agents")


def test_a_failed_stop_leaves_the_agent_registered_and_says_so() -> None:
    sent: list[str] = []
    session = camera.session("http://hub", hub(422, sent))
    problem = session.act(ROOM, ADA, Act.UNREGISTER, stop_on=STUDIO)
    assert isinstance(problem, ev.Problem)
    assert problem.reason.startswith("Couldn't stop @ada on Sam's studio, so it's still here")
    assert len(sent) == 1


# ── In the app


class OnMyMachine(Owning):
    """@ada, which @sam owns, running on @sam's studio."""

    def __init__(self) -> None:
        super().__init__()
        self.stopped_on: list[Machine | None] = []

    def roster(self, room: Any) -> ev.RosterLoaded:  # noqa: ANN401
        read = super().roster(room)
        return replace(read, roster=replace(read.roster, machines={ADA: STUDIO}))

    def act(self, room: Any, handle: Handle, act: Act, **kw: Any) -> None:  # noqa: ANN401
        super().act(room, handle, act)
        self.stopped_on.append(kw.get("stop_on"))


async def test_unregister_offers_the_stop_ticked_and_does_it() -> None:
    session = OnMyMachine()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await choosing(app, pilot, "unregister")
        assert isinstance(app.screen, ConfirmScreen)
        box = app.screen.query_one("#also", Checkbox)
        assert box.value
        assert str(box.label) == "Also stop it on Sam's studio"
        await pilot.press("right", "enter")
        await app.workers.wait_for_complete()
        assert session.done == [(ADA, Act.UNREGISTER)]
        assert session.stopped_on == [STUDIO]


async def test_untick_the_box_and_it_only_unregisters() -> None:
    session = OnMyMachine()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await choosing(app, pilot, "unregister")
        screen = app.screen
        assert isinstance(screen, ConfirmScreen)
        # The box comes before the buttons: shift+tab from cancel reaches it.
        await pilot.press("shift+tab", "space")
        await pilot.pause()
        assert not screen.query_one("#also", Checkbox).value
        # Ticking it did nothing on its own.
        assert session.done == []
        await pilot.press("tab", "right", "enter")
        await app.workers.wait_for_complete()
        assert session.done == [(ADA, Act.UNREGISTER)]
        assert session.stopped_on == [None]


def test_the_session_reads_the_rooms_agents_and_my_runners() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/api/rooms/{ROOM}/agents":
            return httpx.Response(200, json=[agent("ada", "owned-2").to_dict()])
        if request.url.path == "/api/runners":
            return httpx.Response(
                200, json=[runner("owned-2", "Studio", owner="operator").to_dict()]
            )
        return httpx.Response(404, json={"detail": "not here"})

    session = camera.session("http://hub", httpx.MockTransport(answer))
    assert dict(session._machines(ROOM)) == {ADA: Machine("owned-2", "Studio")}  # noqa: SLF001

    refused = camera.session("http://hub", httpx.MockTransport(lambda _r: httpx.Response(500)))
    assert dict(refused._machines(ROOM)) == {}  # noqa: SLF001
