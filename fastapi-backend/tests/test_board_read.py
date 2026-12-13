# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The board as people read it, and what is waiting on a member.

Epics are tasks with parts. Their progress, their path and each part's latest
line are worked out on read, so the CLI and the app draw one answer.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from app.routes.board import BoardEpic, BoardPart, WaitingItem
from app.services import board, message_format, waiting
from app.services.filesystem import get_room_dir, write_memory_file
from app.services.floor import Floor
from app.services.persister import TranscriptRecord, write_transcript

ROOM = "board-room"
NOW = datetime(2026, 10, 17, 12, 0, tzinfo=UTC)
CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "board-vocabulary.json").read_text()
)["epic"]


def thread(name: str) -> str:
    return f"urn:mycelium:episode:{ROOM}:{name}"


def row(key: str, title: str, *, minute: int, **meta: object) -> None:
    """A board row, written by ``by`` (builder unless said), with ``meta`` as frontmatter."""
    by = str(meta.pop("by", "builder"))
    write_memory_file(
        get_room_dir(ROOM),
        key,
        f"# {title}",
        created_by=by,
        created_at=NOW - timedelta(hours=2) + timedelta(minutes=minute),
        extra_meta={"episode": thread(key.split("/")[-1]), **meta},
    )


def said(n: int, sender: str, text: str, minute: int, episode: str | None = None, *, to=()):
    ep = episode or message_format.live_episode_urn(ROOM)
    return TranscriptRecord(
        message_id=f"m{n}",
        sender=sender,
        kind="exchange",
        subkind=None,
        content={
            "content": text,
            "envelope": {
                "header": {
                    "kind": "exchange",
                    "message": {"episode": ep},
                    "participants": {"actors": [{"id": sender}, *({"id": t} for t in to)]},
                },
                "payload": {"type": "reply"},
            },
        },
        recorded_at=(NOW - timedelta(hours=1) + timedelta(minutes=minute)).isoformat(),
    )


@pytest.fixture
def advisory():
    """An epic of five parts: one done, two side by side after it, then two in a line."""
    row(
        "work/advisory",
        "Close out the strcase-utils advisory",
        minute=0,
        by="julia",
        assignee="builder",
    )
    row(
        "work/trace",
        "Trace strcase-utils to the exporter",
        minute=1,
        **{"part-of": "work/advisory", "status": "resolved"},
    )
    row(
        "work/lockfile",
        "Pin strcase-utils to 4.1.2",
        minute=2,
        assignee="builder",
        **{"part-of": "work/advisory", "depends-on": "work/trace"},
    )
    row(
        "work/npm-ci",
        "Switch the nightly build to npm ci",
        minute=3,
        assignee="builder",
        **{"part-of": "work/advisory", "depends-on": ["work/trace"]},
    )
    row(
        "work/dry-run",
        "Run the nightly build once by hand",
        minute=4,
        assignee="julia",
        **{"part-of": "work/advisory", "depends-on": "work/npm-ci"},
    )
    row(
        "work/close-advisory",
        "Mark the advisory closed",
        minute=5,
        **{"part-of": "work/advisory", "depends-on": ["work/dry-run", "work/lockfile"]},
    )
    row(
        "work/cooldown",
        "Hold new releases for seven days",
        minute=6,
        **{"depends-on": "work/advisory"},
    )
    row("work/alerts", "Alert us when an install script runs", minute=7, assignee="reviewer")
    row("work/done-already", "Something finished", minute=8, status="resolved")


class TestContract:
    def test_part_states_and_fields_match_the_contract(self):
        assert list(board.PART_STATES) == CONTRACT["part_states"]
        assert list(BoardPart.model_fields) == CONTRACT["part_fields"]
        assert [f for f in BoardEpic.model_fields if f not in BoardPart.model_fields] == CONTRACT[
            "epic_fields"
        ]
        assert list(waiting.KINDS) == CONTRACT["waiting_kinds"]
        assert list(WaitingItem.model_fields) == CONTRACT["waiting_fields"]


class TestEpics:
    def test_an_epic_has_its_progress_its_lead_and_a_path_that_branches(self, advisory):
        read = board.board(ROOM, NOW)
        [epic] = read["epics"]
        assert epic["key"] == "work/advisory"
        assert (epic["done"], epic["total"]) == (1, 5)
        assert epic["lead"] == "builder"
        assert epic["steps"] == [
            ["work/trace"],
            ["work/lockfile", "work/npm-ci"],
            ["work/dry-run"],
            ["work/close-advisory"],
        ]
        states = {p["key"]: p["state"] for p in epic["path"]}
        assert states == {
            "work/trace": "done",
            "work/lockfile": "working",
            "work/npm-ci": "working",
            "work/dry-run": "waiting",
            "work/close-advisory": "waiting",
        }

    def test_a_status_report_is_read_but_not_listed(self, advisory):
        row("status/launch", "Tokens rotated", minute=9)
        row("work/after", "After the report", minute=10, **{"depends-on": "status/launch"})
        tasks = {t["key"]: t for t in board.board(ROOM, NOW)["tasks"]}
        assert "status/launch" not in tasks
        assert tasks["work/after"]["waiting_on"] == ["status/launch"]

    def test_only_work_is_listed_on_its_own(self, advisory):
        # A decision is a call to make, not work to pick up: it reaches whoever
        # it asks through what's waiting on them, not as a task in Up next.
        row("decisions/release-cooldown", "Take 4.1.5 now?", minute=9)
        row("failed/ci-logs", "CI logs are gone after 30 days", minute=10)
        keys = [t["key"] for t in board.board(ROOM, NOW)["tasks"]]
        assert "decisions/release-cooldown" not in keys
        assert "failed/ci-logs" not in keys

    def test_a_failed_part_reads_as_blocked(self):
        row("work/e", "Epic", minute=0)
        row("failed/dry-run", "Run the nightly build by hand", minute=1, **{"part-of": "work/e"})
        [epic] = board.board(ROOM, NOW)["epics"]
        assert epic["path"][0]["state"] == "blocked"

    def test_an_engines_report_is_never_a_parts_latest_line(self, advisory):
        write_memory_file(
            get_room_dir(ROOM),
            "agents/conductor",
            yaml.safe_dump({"adapter": "engine", "kind": "conductor"}),
            created_by="conductor",
        )
        write_transcript(
            ROOM,
            [
                said(1, "builder", "Opened #504.", 1, thread("lockfile")),
                said(2, "conductor", "✓ review: resolved after 2 step(s).", 2, thread("lockfile")),
            ],
        )
        [epic] = board.board(ROOM, NOW)["epics"]
        pin = next(p for p in epic["path"] if p["key"] == "work/lockfile")
        assert (pin["latest"]["sender"], pin["latest"]["text"]) == ("builder", "Opened #504.")

    def test_other_open_tasks_stand_alone_and_settled_ones_leave(self, advisory):
        read = board.board(ROOM, NOW)
        assert [t["key"] for t in read["tasks"]] == ["work/cooldown", "work/alerts"]
        old = read["tasks"][0]
        assert (old["state"], old["waiting_on"]) == ("waiting", ["work/advisory"])
        assert read["tasks"][1]["state"] == "working"

    def test_each_part_carries_the_newest_line_said_in_its_thread(self, advisory):
        write_transcript(
            ROOM,
            [
                said(1, "builder", "Starting on the lockfile pin.", 1, thread("lockfile")),
                said(2, "reviewer", "Approved #504.\nCI passed too.", 2, thread("lockfile")),
                said(3, "builder", "Unrelated, in the room.", 3),
            ],
        )
        [epic] = board.board(ROOM, NOW)["epics"]
        pin = next(p for p in epic["path"] if p["key"] == "work/lockfile")
        assert pin["latest"]["sender"] == "reviewer"
        assert pin["latest"]["text"] == "Approved #504."
        assert next(p for p in epic["path"] if p["key"] == "work/trace")["latest"] is None

    def test_a_cycle_goes_last_rather_than_breaking_the_read(self):
        row("work/e", "Epic", minute=0)
        row("work/a", "A", minute=1, **{"part-of": "work/e"})
        row("work/b", "B", minute=2, **{"part-of": "work/e", "depends-on": "work/c"})
        row("work/c", "C", minute=3, **{"part-of": "work/e", "depends-on": "work/b"})
        [epic] = board.board(ROOM, NOW)["epics"]
        assert epic["steps"] == [["work/a"], ["work/b", "work/c"]]

    def test_a_nested_epic_is_a_part_of_its_parent_with_its_own_count(self):
        row("work/top", "Top", minute=0)
        row("work/mid", "Mid", minute=1, **{"part-of": "work/top"})
        row("work/leaf", "Leaf", minute=2, **{"part-of": "work/mid", "status": "resolved"})
        read = board.board(ROOM, NOW)
        assert [e["key"] for e in read["epics"]] == ["work/top"]
        [mid] = read["epics"][0]["path"]
        assert (mid["parts"], mid["parts_done"]) == (1, 1)


def closed_row(key: str, title: str, *, days_ago: float, **meta: object) -> None:
    """A settled task, last written ``days_ago`` before NOW, which is when it closed."""
    at = NOW - timedelta(days=days_ago)
    write_memory_file(
        get_room_dir(ROOM),
        key,
        f"# {title}",
        created_by=str(meta.pop("by", "builder")),
        created_at=at - timedelta(hours=1),
        updated_at=at,
        extra_meta={"episode": thread(key.split("/")[-1]), **meta},
    )


class TestClosed:
    """The board's closed list: every settled task, found by its words, newest first."""

    @pytest.fixture
    def history(self):
        closed_row("work/pin-fastcsv", "Pin fastcsv-lite to 2.3.0", days_ago=1, status="resolved")
        closed_row(
            "work/ci-tokens",
            "Rotate the CI tokens",
            days_ago=3,
            assignment="resolved",
            assignment_note_by="sec",
            owner="builder",
        )
        closed_row("work/lock-check", "Check the lockfile in CI", days_ago=9, status="resolved")
        closed_row(
            "work/old-cooldown", "Pause the old cooldown rule", days_ago=20, status="dismissed"
        )
        row("work/still-open", "Hold new releases for seven days", minute=1)
        # Settled, but not a task: a decision isn't listed on its own.
        closed_row("decisions/pin", "Pin to 4.1.2", days_ago=2, status="resolved")

    def test_every_settled_task_newest_closed_first(self, history):
        page = board.closed(ROOM, NOW)
        assert [t["key"] for t in page["tasks"]] == [
            "work/pin-fastcsv",
            "work/ci-tokens",
            "work/lock-check",
            "work/old-cooldown",
        ]
        assert (page["more"], page["total"]) == (False, 4)
        assert page["tasks"][0]["state"] == "done"
        assert page["tasks"][0]["closed_at"] == (NOW - timedelta(days=1)).isoformat()

    def test_parts_of_an_epic_are_listed_too(self, advisory):
        assert "work/trace" in [t["key"] for t in board.closed(ROOM, NOW)["tasks"]]

    def test_who_closed_it_is_who_resolved_it_else_who_held_it(self, history):
        by = {t["key"]: t["closed_by"] for t in board.closed(ROOM, NOW)["tasks"]}
        assert by["work/ci-tokens"] == "sec"
        assert by["work/pin-fastcsv"] is None

    def test_every_word_must_be_in_the_title_or_the_latest_line(self, history, monkeypatch):
        monkeypatch.setattr(
            board,
            "latest_lines",
            lambda _room: {
                thread("lock-check"): {"sender": "builder", "text": "shipped behind a flag"}
            },
        )
        found = lambda q: [t["key"] for t in board.closed(ROOM, NOW, q=q)["tasks"]]  # noqa: E731
        assert found("CI TOKENS") == ["work/ci-tokens"]
        assert found("tokens cooldown") == []
        assert found("flag") == ["work/lock-check"]
        assert board.closed(ROOM, NOW, q="the")["total"] == 3

    def test_before_pages_back_and_more_says_there_is_more(self, history):
        first = board.closed(ROOM, NOW, limit=2)
        assert [t["key"] for t in first["tasks"]] == ["work/pin-fastcsv", "work/ci-tokens"]
        assert (first["more"], first["total"]) == (True, 4)
        cut = datetime.fromisoformat(first["tasks"][-1]["closed_at"])
        rest = board.closed(ROOM, NOW, before=cut, limit=2)
        assert [t["key"] for t in rest["tasks"]] == ["work/lock-check", "work/old-cooldown"]
        assert (rest["more"], rest["total"]) == (False, 4)

    def test_a_page_is_capped(self, history):
        assert len(board.closed(ROOM, NOW, limit=10_000)["tasks"]) == 4
        assert board.CLOSED_PAGE_MAX == 100


class TestRoutes:
    async def test_the_board_and_one_row_read_over_http(self, client, advisory):
        await client.post("/api/rooms", json={"name": ROOM})
        read = (await client.get(f"/api/rooms/{ROOM}/board")).json()
        assert [e["key"] for e in read["epics"]] == ["work/advisory"]
        one = (await client.get(f"/api/rooms/{ROOM}/board/work/advisory")).json()
        assert one["total"] == 5
        done = (await client.get(f"/api/rooms/{ROOM}/board/work/done-already")).json()
        assert (done["state"], done["path"]) == ("done", [])
        missing = await client.get(f"/api/rooms/{ROOM}/board/work/nope")
        assert missing.status_code == 404

    async def test_closed_reads_over_http_and_isn_t_taken_for_a_key(self, client, advisory):
        await client.post("/api/rooms", json={"name": ROOM})
        resp = await client.get(f"/api/rooms/{ROOM}/board/closed", params={"q": "trace"})
        assert resp.status_code == 200, resp.text
        page = resp.json()
        assert [t["key"] for t in page["tasks"]] == ["work/trace"]
        assert (page["more"], page["total"]) == (False, 1)
        assert page["tasks"][0]["closed_at"]
        bad = await client.get(f"/api/rooms/{ROOM}/board/closed", params={"before": "last tuesday"})
        assert bad.status_code == 422

    async def test_waiting_reads_over_http(self, client, advisory):
        await client.post("/api/rooms", json={"name": ROOM})
        resp = await client.get(f"/api/rooms/{ROOM}/waiting", params={"for": "@julia"})
        assert resp.status_code == 200
        assert resp.json()["handle"] == "julia"


class TestWaiting:
    def test_an_unanswered_ask_a_task_and_nothing_twice(self, advisory, monkeypatch):
        # The room's live log, as a running hub holds it.
        monkeypatch.setattr(
            waiting,
            "_records",
            lambda room: [
                said(
                    1,
                    "builder",
                    "@julia take 4.1.5, or pin 4.1.2?",
                    1,
                    thread("lockfile"),
                ),
                said(2, "builder", "@julia and one more thing", 2, thread("lockfile")),
                said(3, "builder", "@julia answered already?", 3, thread("npm-ci")),
                said(4, "julia", "Yes, go ahead.", 4, thread("npm-ci")),
                said(5, "builder", "@julia this one's done", 5, thread("done-already")),
                said(6, "builder", "@reviewer not for julia", 6, thread("alerts")),
            ],
        )
        items = waiting.waiting(ROOM, "julia", NOW)
        assert [(i["kind"], i["key"]) for i in items] == [("ask", "work/lockfile")]
        ask = items[0]
        assert ask["text"] == "@julia and one more thing"
        assert ask["count"] == 2
        assert (ask["epic"], ask["epic_title"]) == (
            "work/advisory",
            "Close out the strcase-utils advisory",
        )

    def test_an_ask_shows_the_line_that_asks_this_member(self, advisory, monkeypatch):
        # The message opens by asking someone else; julia is asked further down.
        text = "@reviewer could you review #504?\n\nThe tests pass.\n@julia ok to ship it after?"
        monkeypatch.setattr(
            waiting, "_records", lambda room: [said(1, "builder", text, 1, thread("lockfile"))]
        )
        [ask] = waiting.waiting(ROOM, "julia", NOW)
        assert ask["text"] == "@julia ok to ship it after?"
        theirs = waiting.waiting(ROOM, "reviewer", NOW)[0]
        assert (theirs["kind"], theirs["text"]) == ("ask", "@reviewer could you review #504?")

    def test_a_task_waits_on_its_holder_once_nothing_is_ahead_of_it(self, advisory):
        # The dry run waits on npm ci, so it isn't waiting on julia yet.
        assert waiting.waiting(ROOM, "julia", NOW) == []
        reviewer = waiting.waiting(ROOM, "reviewer", NOW)
        assert [(i["kind"], i["key"]) for i in reviewer] == [("task", "work/alerts")]
        # builder leads the epic, but it has open parts: those are what wait on builder.
        assert [i["key"] for i in waiting.waiting(ROOM, "builder", NOW)] == [
            "work/npm-ci",
            "work/lockfile",
        ]

    def test_a_floor_given_to_the_member_is_its_turn(self, advisory, monkeypatch):
        from app.services.room_channels import manager

        given = NOW - timedelta(minutes=12)
        floor = Floor(thread("alerts"), "conductor", frozenset({"julia"}), given)
        monkeypatch.setattr(manager, "floors_of", lambda room: [floor])
        items = waiting.waiting(ROOM, "julia", NOW)
        assert [(i["kind"], i["key"], i["sender"], i["at"]) for i in items] == [
            ("turn", "work/alerts", "conductor", given.isoformat())
        ]

    def test_re_holding_the_same_turn_keeps_when_it_was_given(self):
        # Equal floors compare equal whatever their time, so a re-hold raises
        # no notice, and the turn keeps waiting from when it was first given.
        first = Floor(thread("a"), "conductor", frozenset({"julia"}), NOW)
        again = Floor(thread("a"), "conductor", frozenset({"julia"}), NOW + timedelta(minutes=5))
        assert first == again
