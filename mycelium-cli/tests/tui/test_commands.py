# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The composer's ``/`` commands: what a line does or why it can't, what
each argument offers as it's typed, and what's sent to the hub. The rules
the app shares are held by ``test_command_contract.py``; these are the TUI's
own: its plans, its questions, and its requests."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from mycelium.tui.data.commands import Commands
from mycelium.tui.shots import camera
from mycelium.tui.state import events as ev
from mycelium.tui.state.commands import plans
from mycelium.tui.state.commands.machines import Program, Runner
from mycelium.tui.state.commands.plans import (
    AddEngine,
    EditMemory,
    FileTask,
    Ran,
    Refused,
    SaveSchedule,
    Shown,
    StartAgent,
    StartThread,
    WriteMemory,
)
from mycelium.tui.state.completion.offering import Known, offering
from mycelium.tui.state.completion.typing import put, typing_at
from mycelium.tui.state.memory import Listing, Skill
from mycelium.tui.state.model import Handle, Member, MemberKind, MemoryKey
from tests.tui.conftest import ROOM, T0

CLAUDE = Program("claude-code", "Claude Code", "2.1.2 (Claude Code)", launchable=True)
CODEX = Program("codex", "Codex", launchable=True)
LAPTOP = Runner(
    "r-laptop",
    "laptop",
    herdr=True,
    roots=("/home/sam/code", "/home/sam/notes"),
    programs=(CLAUDE,),
)
DESK = Runner("r-desk", "desk", herdr=True, roots=("/Users/sam",), programs=(CODEX, CLAUDE))
ASLEEP = Runner("r-asleep", "asleep", herdr=False, programs=(CLAUDE,))


def planned(text: str, runners: list[Runner] | None = None) -> Any:  # noqa: ANN401
    return plans.plan(text, "sam", runners)


# ── What a line does


def test_a_message_is_no_command() -> None:
    assert planned("hello /task") is None
    assert planned("/tasks to do") is None


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("/task", "Say what it is: /task <what…>"),
        ("/thread   ", "Say what it's about: /thread <title…>"),
        ("/agent scout", "Say the harness: /agent <handle> <harness> [folder] [machine]"),
        ("/engine", "Say the kind: /engine <kind> [handle]"),
    ],
)
def test_a_missing_argument_is_named_before_anything_runs(text: str, said: str) -> None:
    assert planned(text) == Refused(said)


def test_a_reader_with_no_handle_runs_nothing() -> None:
    assert plans.plan("/task fix it", None) == Refused(plans.READ_ONLY)


def test_task_files_what_the_line_says() -> None:
    assert planned("/task @ana pin the package ! #security") == FileTask(
        {"title": "pin the package", "handle": "sam", "assignee": "ana"},
        {"priority": "high", "tags": ["security"]},
    )


def test_memory_writes_or_opens_the_editor_where_its_key_says() -> None:
    assert planned("/memory context/plan/ Ship on Friday.") == WriteMemory(
        "context/plan", "Ship on Friday."
    )
    assert planned("/memory context/plan") == EditMemory("context/plan")
    # The person's editor can't ask where it goes, so the key comes first.
    assert planned("/memory").said.startswith("Say where it goes")
    assert planned("/memory Context/Plan hi") == Refused(
        "Use lowercase letters, digits, - and _, with / between folders. "
        "The key is folder/name, as in context/launch-plan."
    )


def test_thread_starts_a_page_named_for_its_title() -> None:
    assert planned("/thread Release cooldown?") == StartThread(
        "context/release-cooldown", "Release cooldown?"
    )
    assert planned("/thread ???") == Refused("Say what it's about in words, so it has a name.")


def test_engine_takes_a_kind_the_hub_runs_and_a_handle() -> None:
    assert planned("/engine Conductor") == AddEngine("conductor", "conductor")
    assert planned("/engine worker @Fixer") == AddEngine("fixer", "worker")
    assert planned("/engine aligner") == Refused(
        "There's no aligner engine. It can be conductor, synthesizer, persona, worker, "
        "verifier, hello."
    )
    assert planned("/engine hello a.b").said.startswith("@a.b can't be a handle")


def test_schedule_saves_what_the_form_would() -> None:
    plan = planned("/schedule @scout daily 9:30 check the board")
    assert isinstance(plan, SaveSchedule)
    assert plan.fields == {
        "name": "scout-always",
        "owner": "scout",
        "prompt": "check the board",
        "check": "always",
        "created_by": "sam",
        "cron": "30 9 * * *",
    }
    assert planned("/schedule @scout").fields["every"] == "30m"
    assert planned("/schedule 15m look").said.startswith("Say which agent it wakes")


def test_agent_starts_on_the_first_machine_that_can() -> None:
    plan = planned("/agent @Scout codex", [LAPTOP, DESK])
    assert plan == StartAgent(DESK, "scout", CODEX, None)
    plan = planned("/agent scout claude-code ~/code/transit laptop", [LAPTOP, DESK])
    assert plan == StartAgent(LAPTOP, "scout", CLAUDE, "/home/sam/code/transit")


@pytest.mark.parametrize(
    ("text", "runners", "said"),
    [
        ("/agent scout codex", [], "None of your machines is connected."),
        ("/agent scout codex ~ attic", [LAPTOP], "None of your machines is called attic."),
        ("/agent scout claude-code", [ASLEEP], "herdr isn't running on asleep."),
        ("/agent scout gemini", [LAPTOP], "laptop can't start gemini. It can start claude-code."),
        ("/agent -x codex", [DESK], "@-x can't be a handle"),
    ],
)
def test_agent_says_why_it_cant_start(text: str, runners: list[Runner], said: str) -> None:
    refused = planned(text, runners)
    assert isinstance(refused, Refused)
    assert refused.said.startswith(said)


def test_only_a_schedule_asks_first() -> None:
    schedule = plans.asking(planned("/schedule @scout 1h check the board"))
    assert schedule is not None
    assert schedule.title == "Wake @scout every 1h?"
    assert "saves the schedule scout-always" in schedule.says
    assert "“check the board”" in schedule.says
    for plan in (
        # The machine asks there, so the TUI doesn't too.
        StartAgent(LAPTOP, "scout", CLAUDE, "/home/sam/code"),
        planned("/task x"),
        planned("/memory a/b c"),
        planned("/thread t"),
        planned("/engine hello"),
    ):
        assert plans.asking(plan) is None


# ── What's offered as it's typed

MEMBERS = {
    Handle("scout"): Member(Handle("scout"), MemberKind.AGENT, owner=Handle("sam")),
    Handle("ana"): Member(Handle("ana"), MemberKind.PERSON),
    Handle("conductor"): Member(Handle("conductor"), MemberKind.ENGINE),
}
KNOWN = Known(
    members=MEMBERS,
    you=Handle("sam"),
    memories=(
        Listing(MemoryKey("context/goal"), "Goal", T0),
        Listing(MemoryKey("context/plan"), "Plan", T0),
    ),
    skills=(Skill("take-a-task", "Pick up work"), Skill("triage")),
    machines=(LAPTOP, DESK),
)


def offered(text: str) -> Any:  # noqa: ANN401
    typing = typing_at(text, len(text))
    return None if typing is None else offering(text, len(text), typing, KNOWN)


def test_a_slash_to_start_lists_the_commands_then_the_skills() -> None:
    found = offered("/t")
    assert [o.label for o in found.found] == ["/task", "/thread", "/take-a-task", "/triage"]
    assert found.ask == "skills"
    # Later in a message, a command wouldn't run: skills alone.
    assert [o.label for o in offered("see /t").found] == ["/take-a-task", "/triage"]


def test_an_argument_lists_its_values_lit_unless_it_can_be_left_out() -> None:
    engines = offered("/engine ")
    assert engines.found[0].insert == "conductor"
    assert engines.found[0].detail.startswith("kind · Runs a protocol")
    assert engines.lit
    timings = offered("/schedule @scout ")
    assert [o.insert for o in timings.found][:2] == ["15m", "30m"]
    assert not timings.lit
    assert offered("/schedule @scout 3").lit
    agents = offered("/schedule ")
    assert [o.insert for o in agents.found] == ["@scout"]


def test_a_value_typed_in_full_offers_nothing_so_enter_sends() -> None:
    assert offered("/engine hello").found == []


def test_agent_offers_what_its_machines_start_and_their_folders() -> None:
    programs = offered("/agent scout ")
    assert [(o.insert, o.detail) for o in programs.found] == [
        ("claude-code", "harness · Claude Code 2.1.2 on laptop"),
        ("codex", "harness · Codex on desk"),
    ]
    assert programs.ask == "machines"
    folders = offered("/agent scout codex ")
    assert [o.insert for o in folders.found] == ["~"]
    machines = offered("/agent scout codex ~ ")
    assert [(o.insert, o.detail) for o in machines.found] == [
        ("r-laptop", "machine · laptop · herdr"),
        ("r-desk", "machine · desk · herdr"),
    ]


def test_a_new_handle_opens_nothing_not_even_a_mention() -> None:
    assert typing_at("/agent @sc", 10) is None
    assert typing_at("/engine hello @sc", 17) is None
    # Elsewhere in a command, a mention is a mention.
    assert offered("/task ask @an").found[0].id == "ana"


def test_a_folder_picked_keeps_the_cursor_in_the_key() -> None:
    text = "/memory co"
    found = offered(text)
    assert [o.insert for o in found.found] == ["context/"]
    typing = typing_at(text, len(text))
    assert typing is not None
    assert put(text, typing, found.found[0]) == ("/memory context/", 16)
    assert [o.insert for o in offered("/memory context/").found] == ["context/goal", "context/plan"]


# ── What's sent


class Hub:
    """A hub that records what it's sent and answers each route."""

    def __init__(
        self,
        *,
        existing: int | None = None,
        taken: bool = False,
        text: Any = "",  # noqa: ANN401
        said: str | None = None,
    ) -> None:
        self.sent: list[tuple[str, str, Any]] = []
        self.existing = existing
        self.taken = taken
        self.text = text
        #: Its searchable text, when that's not its value.
        self.said = said

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body: Any = json.loads(request.content) if request.content else {}
        path = request.url.path
        self.sent.append((request.method, path, body))
        if request.method == "GET" and path == "/api/runners":
            return httpx.Response(200, json=RUNNERS)
        if request.method == "GET" and "/memory/" in path:
            if self.existing is None:
                return httpx.Response(404, json={"detail": "no such memory"})
            key = path.rsplit("/memory/", 1)[1]
            found = _memory(key, self.existing, self.text)
            if self.said is not None:
                found["content_text"] = self.said
            return httpx.Response(200, json=found)
        if path.endswith("/memory"):
            if self.taken:
                return httpx.Response(409, json={"detail": "it's there already"})
            return httpx.Response(201, json=[_memory(body["items"][0]["key"], 1)])
        if path.endswith("/tasks"):
            return httpx.Response(201, json=_memory(body.get("key") or "work/fix-it", 1))
        if path.endswith("/fields"):
            return httpx.Response(200, json={"key": body["key"], "fields": body["fields"]})
        if path.endswith("/engines"):
            if body["handle"] == "taken":
                return httpx.Response(409, json={"detail": "@taken is in the room already"})
            return httpx.Response(201, json={"handle": body["handle"], "adapter": "engine"})
        if path.endswith("/schedules"):
            at = T0.isoformat()
            return httpx.Response(
                201,
                json={
                    **body,
                    "state": "active",
                    "paused": False,
                    "created_at": at,
                    "updated_at": at,
                    "expires_at": at,
                },
            )
        if path.endswith("/agents"):
            return httpx.Response(201, json=_job())
        return httpx.Response(404)


def _memory(key: str, version: int, value: Any = "") -> dict[str, Any]:  # noqa: ANN401
    at = T0.isoformat()
    return {
        "id": "0b6e1b0c-6f0e-4c64-9a4a-2f0d6f1d7a11",
        "room_name": ROOM,
        "key": key,
        "value": value,
        "created_by": "sam",
        "version": version,
        "created_at": at,
        "updated_at": at,
    }


def _job() -> dict[str, Any]:
    at = T0.isoformat()
    return {"id": "j1", "runner": "r-laptop", "kind": "launch", "created_at": at, "updated_at": at}


def _runner(rid: str, label: str, owner: str, *, connected: bool = True) -> dict[str, Any]:
    at = T0.isoformat()
    return {
        "id": rid,
        "label": label,
        "connected": connected,
        "last_seen": at,
        "started_at": at,
        "owner": owner,
        "herdr": True,
        "roots": ["/home/sam/code"],
        "frameworks": [
            {"id": "claude-code", "name": "Claude Code", "command": "claude", "launchable": True}
        ],
    }


RUNNERS = [
    _runner("r-laptop", "laptop", "@sam"),
    _runner("r-ana", "ana's", "@ana"),
    _runner("r-old", "old", "@sam", connected=False),
]


def commands(hub: Hub) -> Commands:
    return Commands(
        camera.client("http://hub", httpx.MockTransport(hub)), Handle("sam"), here=lambda: None
    )


def test_machines_are_the_persons_own_connected_ones() -> None:
    found = commands(Hub()).machines()
    assert not isinstance(found, ev.Problem)
    assert [(r.id, r.name, [p.id for p in r.programs]) for r in found] == [
        ("r-laptop", "laptop", ["claude-code"])
    ]


def test_task_files_through_the_tasks_route_then_writes_its_fields() -> None:
    hub = Hub()
    ran = commands(hub).run(ROOM, planned("/task @ana fix it ! #ops"))
    assert ran == Ran("Filed work/fix-it.")
    assert hub.sent == [
        (
            "POST",
            f"/api/rooms/{ROOM}/tasks",
            {"title": "fix it", "handle": "sam", "assignee": "ana"},
        ),
        (
            "POST",
            f"/api/rooms/{ROOM}/fields",
            {
                "key": "work/fix-it",
                "handle": "sam",
                "fields": {"priority": "high", "tags": ["ops"]},
            },
        ),
    ]


def test_a_question_is_filed_as_a_decision() -> None:
    hub = Hub()
    commands(hub).run(ROOM, planned("/task should we pin it?"))
    assert hub.sent[0][2]["key"] == "decisions/should-we-pin-it"


def test_memory_replaces_only_the_version_seen() -> None:
    hub = Hub()
    assert commands(hub).run(ROOM, WriteMemory("context/plan", "Ship", 3)) == Ran(
        "Updated context/plan."
    )
    item = hub.sent[-1][2]["items"][0]
    assert item == {
        "key": "context/plan",
        "value": "Ship",
        "content_text": "Ship",
        "created_by": "sam",
        "embed": True,
        "base_version": 3,
    }
    # Nothing read first: the version sent is the one seen, not the one there now.
    assert [m for m, _, _ in hub.sent] == ["POST"]
    # A page the list didn't hold is written as the app writes it.
    hub = Hub()
    assert commands(hub).run(ROOM, WriteMemory("context/new", "Hi")) == Ran("Saved context/new.")
    assert "base_version" not in hub.sent[-1][2]["items"][0]
    # One that wasn't there when the editor opened must still not be.
    commands(hub).run(ROOM, WriteMemory("context/new", "Hi", 0))
    assert hub.sent[-1][2]["items"][0]["base_version"] == 0


def test_memory_changed_since_it_was_seen_is_refused_not_overwritten() -> None:
    hub = Hub(taken=True)
    assert commands(hub).run(ROOM, WriteMemory("context/plan", "Ship", 3)) == ev.Problem(
        "context/plan changed since you saw it, so this wasn't saved."
    )


def test_memory_opens_in_the_editor_as_it_is() -> None:
    hub = Hub(existing=4, text="# Plan")
    assert commands(hub).shown(ROOM, "context/plan") == Shown("# Plan", 4)
    assert commands(Hub()).shown(ROOM, "context/new") == Shown("", 0)
    # Structured data isn't opened as text, even with text to search by.
    for hub in (Hub(existing=2, text={"a": 1}), Hub(existing=2, text={"a": 1}, said="a is 1")):
        structured = commands(hub).shown(ROOM, "context/data")
        assert isinstance(structured, ev.Problem)
        assert "holds structured data" in structured.reason
        assert "mycelium memory set context/data" in structured.reason


def test_what_the_editor_left_is_saved_only_when_it_says_something_new() -> None:
    page = Shown("# Plan", 4)
    assert plans.edited("context/plan", page, "  \n") == Ran(
        "Nothing was written, so context/plan wasn't saved."
    )
    assert plans.edited("context/plan", page, "# Plan") == Ran(
        "Nothing changed, so context/plan wasn't saved."
    )
    assert plans.edited("context/plan", page, "# Plan\nMore") == WriteMemory(
        "context/plan", "# Plan\nMore", 4
    )


def test_an_inline_memory_takes_the_version_its_list_showed() -> None:
    write = planned("/memory context/plan Ship")
    assert plans.seen(write, {"context/plan": 4}) == WriteMemory("context/plan", "Ship", 4)
    assert plans.seen(write, {}) == WriteMemory("context/plan", "Ship")
    assert plans.seen(write, None) == write
    edit = planned("/memory context/plan")
    assert plans.seen(edit, {"context/plan": 4}) == edit


def test_thread_makes_its_page_only_if_it_isnt_there_and_opens_it() -> None:
    hub = Hub()
    ran = commands(hub).run(ROOM, StartThread("context/lockfiles", "Lockfiles"))
    assert ran == Ran("Started context/lockfiles.", opens="context/lockfiles")
    item = hub.sent[-1][2]["items"][0]
    assert (item["value"], item["base_version"]) == ("# Lockfiles", 0)
    ran = commands(Hub(taken=True)).run(ROOM, StartThread("context/lockfiles", "Lockfiles"))
    assert ran == Ran("Opened context/lockfiles, which was already there.", opens="context/lockfiles")


def test_engine_schedule_and_agent_go_through_their_routes() -> None:
    hub = Hub()
    run = commands(hub).run
    assert run(ROOM, AddEngine("conductor", "conductor")) == Ran(
        "Added @conductor. Mention it to put it to work."
    )
    assert hub.sent[-1][2] == {
        "handle": "conductor",
        "kind": "conductor",
        "description": "",
        "created_by": "sam",
    }
    assert run(ROOM, planned("/schedule @scout 1h look")) == Ran(
        "Saved scout-always. It wakes @scout on its timer."
    )
    assert hub.sent[-1][1] == f"/api/rooms/{ROOM}/schedules"
    assert run(ROOM, StartAgent(LAPTOP, "scout", CLAUDE, None)) == Ran(
        "Asked laptop to start @scout with Claude Code."
    )
    assert hub.sent[-1][1:] == (
        "/api/runners/r-laptop/agents",
        {
            "room": ROOM,
            "handle": "scout",
            "framework": "claude-code",
            "cwd": None,
            "created_by": "sam",
            "description": "",
            "worktree": False,
        },
    )


def test_a_refusal_says_the_hubs_own_words() -> None:
    ran = commands(Hub()).run(ROOM, AddEngine("taken", "hello"))
    assert ran == ev.Problem("Couldn't add @taken: @taken is in the room already")
