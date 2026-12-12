# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The board peek: read from the hub's typed board, split into the app's
sections, and said in the app's words."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from mycelium.tui.data import frames, reads
from mycelium.tui.peeks import moves_board
from mycelium.tui.render import board as words
from mycelium.tui.render.markdown import first_line
from mycelium.tui.render.palette import DARK
from mycelium.tui.render.when import ago
from mycelium.tui.state import events as ev
from mycelium.tui.state.board import (
    Board,
    Epic,
    Latest,
    Part,
    PartState,
    Waiting,
    WaitingKind,
    sections,
)
from mycelium.tui.state.model import (
    Episode,
    Handle,
    MemoryKey,
    MessageId,
    Notice,
    RoomName,
    RoomSettings,
)
from mycelium.tui.state.navigation import Peek, ThreadRoute, Trail
from mycelium.tui.state.room import RoomState, reduce
from mycelium_backend_client.models import BoardRead, WaitingRead
from tests.tui.conftest import ROOM, T0

VOCABULARY = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "board-vocabulary.json").read_text()
)["epic"]
YOU = Handle("sam")


def part(key: str, state: PartState, **more) -> Part:  # noqa: ANN003
    return Part(key=MemoryKey(key), title=key.split("/")[-1], state=state, **more)


def test_the_states_and_kinds_are_the_contracts() -> None:
    assert [s.value for s in PartState if s is not PartState.UNKNOWN] == VOCABULARY["part_states"]
    assert [k.value for k in WaitingKind if k is not WaitingKind.UNKNOWN] == (
        VOCABULARY["waiting_kinds"]
    )


def test_a_state_or_kind_a_newer_hub_adds_shows_plainly() -> None:
    assert PartState("paused") is PartState.UNKNOWN
    assert WaitingKind("nudge") is WaitingKind.UNKNOWN
    odd = part("work/odd", PartState("paused"))
    # Listed with what's going on, never dropped, and said as unknown.
    assert sections(Board(tasks=(odd,))).running == (odd,)
    assert words.STANDING[odd.state] == "Unknown"
    assert words.waiting_word(Waiting(WaitingKind("nudge"))) == "For you"


def test_the_hubs_board_reads_into_values() -> None:
    read = BoardRead.from_dict({
        "epics": [{
            "key": "work/pay", "title": "Pay", "state": "working", "done": 1, "total": 2,
            "lead": "@ada", "episode": "urn:mycelium:episode:orchard:e1",
            "steps": [["work/b"], ["work/a"]],
            "path": [
                {"key": "work/a", "title": "A", "state": "open", "waiting_on": ["work/b"]},
                {"key": "work/b", "title": "B", "state": "done",
                 "latest": {"sender": "@bram", "text": "shipped", "at": "2026-08-28T17:00:00Z"}},
            ],
        }],
        "tasks": [{"key": "work/c", "title": "C", "state": "working", "holder": "cleo"}],
    })  # fmt: skip
    waiting = WaitingRead.from_dict(
        {
            "handle": "sam",
            "items": [{"kind": "approve", "ask_kind": "choose", "sender": "ada", "text": "Which?"}],
        }
    )
    board = reads.board(read)
    (epic,) = board.epics
    assert epic.lead == "ada"
    assert epic.part.episode == "urn:mycelium:episode:orchard:e1"
    assert [(n, p.key) for n, p in epic.in_order()] == [(1, "work/b"), (2, "work/a")]
    assert epic.path[1].latest == Latest(Handle("bram"), "shipped", T0.replace(hour=17, minute=0))
    assert board.tasks[0].holder == "cleo"
    assert reads.waiting(waiting) == (
        Waiting(WaitingKind.APPROVE, sender=Handle("ada"), text="Which?", ask_kind="choose"),
    )


def test_sections_split_as_the_apps_board_does() -> None:
    board = Board(
        tasks=(
            part("work/run", PartState.WORKING),
            part("work/stop", PartState.BLOCKED),
            part("work/new", PartState.OPEN),
            part("work/after", PartState.WAITING),
            part("work/mine", PartState.OPEN),
        ),
    )
    split = sections(board, (Waiting(WaitingKind.TASK, key="work/mine"),))
    assert [t.key for t in split.running] == ["work/run", "work/stop"]
    # A task waiting on you is listed there, and not again under what's next.
    assert [t.key for t in split.next] == ["work/new", "work/after"]
    assert not split.empty
    assert sections(Board()).empty


def test_the_summary_counts_in_sentences() -> None:
    epic = Epic(part("work/e", PartState.WORKING), 0, 1, path=(part("work/p", PartState.WORKING),))
    board = Board(epics=(epic,), tasks=(part("work/n", PartState.OPEN),))
    assert words.summary(board, sections(board)) == (
        "Nothing needs you. 1 task is being worked on. 1 is up next."
    )
    waiting = (Waiting(WaitingKind.TASK), Waiting(WaitingKind.TURN))
    assert words.summary(Board(), sections(Board(), waiting)) == "2 things need you."


def test_a_rows_line_is_whats_said_else_why_it_cant_go_on() -> None:
    titles = {"work/b": "Write the schema"}
    holder = Handle("ada")
    said = part("work/a", PartState.WORKING, holder=holder, latest=Latest(holder, "on it"))
    assert words.human_line(said, titles) == "on it"
    other = part("work/a", PartState.WORKING, holder=holder, latest=Latest(Handle("bram"), "ping"))
    assert words.human_line(other, titles) == "bram: ping"
    assert (
        words.human_line(part("failed/x", PartState.BLOCKED), titles) == "It failed and needs a fix"
    )
    after = part("work/a", PartState.WAITING, waiting_on=("work/b",))
    assert words.human_line(after, titles) == "Starts after Write the schema"
    after = part("work/a", PartState.WAITING, waiting_on=("work/b", "work/c"))
    assert words.human_line(after, titles) == "Starts after 2 other tasks"


def test_who_has_it_says_you_for_you() -> None:
    assert words.who_has_it(part("w/a", PartState.WORKING, holder=YOU), YOU) == "you"
    assert words.who_has_it(part("w/a", PartState.OPEN, assignee=Handle("ada")), YOU) == "@ada"
    assert words.who_has_it(part("w/a", PartState.OPEN), YOU) is None


def test_waiting_rows_in_the_apps_words() -> None:
    ask = Waiting(WaitingKind.ASK, sender=Handle("ada"), text="@sam, can you look?")
    assert words.waiting_line(ask, YOU) == "Can you look?"
    assert words.waiting_line(Waiting(WaitingKind.ASK, sender=Handle("ada")), YOU) == (
        "ada asked you something"
    )
    assert words.waiting_line(Waiting(WaitingKind.TURN), YOU) == "A flow is waiting on you"
    approval = Waiting(WaitingKind.APPROVE, text="Ship **it**?\n\nIt's ready.")
    assert words.waiting_title(approval) == "Ship it?"
    assert words.waiting_line(approval, YOU) == "In the room"
    assert words.waiting_word(Waiting(WaitingKind.APPROVE, ask_kind="question")) == "Answer?"
    assert words.waiting_word(Waiting(WaitingKind.APPROVE, ask_kind="choose")) == "Pick"
    assert words.waiting_word(Waiting(WaitingKind.TASK)) == "Yours"


def test_an_asks_first_line_is_its_plain_words() -> None:
    assert first_line("- keep `old` [form](x) **one** week\nmore") == "keep old form one week more"
    assert first_line("# Ship?\n\nbody") == "Ship?"
    assert first_line("") == ""


def test_a_task_gone_quiet_and_how_long_ago() -> None:
    old = part("w/a", PartState.WORKING, updated_at=T0 - timedelta(hours=4))
    assert words.is_quiet(old, T0)
    assert not words.is_quiet(part("w/a", PartState.WORKING, updated_at=T0), T0)
    assert ago(T0 - timedelta(minutes=5), T0) == "5m"
    assert ago(T0 - timedelta(days=2, hours=1), T0) == "2d"
    assert ago(None, T0) == ""


def test_every_row_that_names_a_thread_opens_it() -> None:
    episode = Episode("urn:mycelium:episode:orchard:t1")
    board = Board(tasks=(part("work/a", PartState.WORKING, episode=episode),))
    drawn = words.lines(board, sections(board), DARK, YOU, T0)
    assert [line.episode for line in drawn if line.selectable] == [episode]


def test_the_room_brings_whats_waiting_and_the_board_comes_when_read() -> None:
    mine = (Waiting(WaitingKind.TASK, key="w/a"),)
    state = reduce(RoomState(ROOM), ev.Loaded(ROOM, (), (), (), (), RoomSettings(), mine))
    # The room's read brings only what's waiting, for the count; not the board.
    assert (state.waiting, state.board) == (mine, None)
    board = Board(tasks=(part("w/a", PartState.OPEN),))
    read = reduce(state, ev.BoardLoaded(ROOM, board, ()))
    assert (read.board, read.waiting) == (board, ())
    # A board read that couldn't ask about you keeps the count it had.
    assert reduce(state, ev.BoardLoaded(ROOM, board, None)).waiting == mine
    assert reduce(state, ev.WaitingLoaded(ROOM, ())).waiting == ()
    assert reduce(state, ev.BoardLoaded(RoomName("elsewhere"), board, ())) == state


def test_what_moves_the_board() -> None:
    assert moves_board(ev.MemoryChanged())
    notice = Notice(MessageId("n1"), T0, "filed", "work/a")
    assert moves_board(ev.Arrived(notice))
    assert not moves_board(ev.FeedChanged(up=True))
    assert frames.frame({"message_type": "memory_changed"}, ROOM, T0) == ev.MemoryChanged()


def test_a_peek_stays_open_across_the_trail() -> None:
    trail = Trail.at(ROOM).toggle(Peek.BOARD)
    thread = trail.to(ThreadRoute(ROOM, Episode("urn:mycelium:episode:orchard:t1")))
    assert thread.peek is Peek.BOARD
    assert thread.back().peek is Peek.BOARD
    assert thread.toggle(Peek.BOARD).peek is None
    assert Trail.at(ROOM, peek=Peek.BOARD).closed().peek is None
