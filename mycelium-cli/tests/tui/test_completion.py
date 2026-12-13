# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Completion in the composer: when a mention, a memory or a skill is being
typed, what it could be, what a pick puts in, and the draft's keys while the
list is open."""

from __future__ import annotations

import threading
from typing import Any

import pytest

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state import events as ev
from mycelium.tui.state.completion import references
from mycelium.tui.state.completion.mentions import Reach, offered, rank
from mycelium.tui.state.completion.typing import Offer, Typing, put, typing_at
from mycelium.tui.state.memory import Listing, Skill
from mycelium.tui.state.model import (
    Episode,
    Handle,
    Member,
    MemberKind,
    MemoryKey,
    RoomSettings,
)
from tests.tui.conftest import ROOM, T0

SAM = Handle("sam")
MEMBERS = {
    SAM: Member(SAM, MemberKind.PERSON),
    Handle("zed"): Member(Handle("zed"), MemberKind.PERSON),
    Handle("builder"): Member(Handle("builder"), MemberKind.AGENT, owner=Handle("zed")),
    Handle("bolt"): Member(Handle("bolt"), MemberKind.PERSON),
    Handle("conductor"): Member(Handle("conductor"), MemberKind.ENGINE),
}


MEMORIES = (
    Listing(MemoryKey("work/add-strcase-pin"), "Add the strcase-utils pin", T0),
    Listing(MemoryKey("decisions/strcase-pin-version"), "decisions/strcase-pin-version", T0),
    Listing(MemoryKey("status/this-week"), "This week", T0),
)
SKILLS = (Skill("review", "How to review a pull request"), Skill("release"), Skill("triage"))


def at_end(text: str) -> Typing | None:
    return typing_at(text, len(text))


# ── When a mention is being typed


@pytest.mark.parametrize(
    ("text", "sigil", "query"),
    [
        ("@", "", ""),
        ("hi @bu", "", "bu"),
        ("(@bu", "", "bu"),
        ("<@bu", "", "bu"),
        ("@~bu", "~", "bu"),
        ("@!BU", "!", "bu"),
        ("line\n@sam:te", "", "sam:te"),
    ],
)
def test_a_mention_is_typed_where_one_counts(text: str, sigil: str, query: str) -> None:
    typing = at_end(text)
    assert typing is not None
    assert (typing.sigil, typing.query) == (sigil, query)
    assert text[typing.start] == "@"


@pytest.mark.parametrize("text", ["ana@example", "word@", "`@bu", "```\n@bu", "@bu ", "@@"])
def test_an_at_in_a_word_an_email_or_code_opens_nothing(text: str) -> None:
    assert at_end(text) is None


def test_the_whole_word_counts_past_the_cursor() -> None:
    text = "hi @~builder there"
    typing = typing_at(text, text.index("~") + 1)
    assert typing == Typing("mention", 3, 12, "~", "builder")


# ── Who it could be


def test_a_match_ranks_by_start_then_inside_then_letters_in_order() -> None:
    assert rank("bu", "builder") == 0
    assert rank("ild", "builder") == 1
    assert rank("bdr", "builder") == 2
    assert rank("x", "builder") is None
    assert rank("", "anyone") == 0


def test_offers_are_best_first_then_people_then_agents_then_engines_never_you() -> None:
    every = offered(Typing("mention", 0, 1, "", ""), MEMBERS, SAM)
    assert [o.id for o in every] == ["bolt", "zed", "builder", "conductor", "here", "all"]
    assert [o.detail for o in every] == [
        "person",
        "person",
        "agent · @zed's",
        "engine",
        "group · in the room",
        "group · in the room",
    ]
    b = offered(Typing("mention", 0, 2, "", "b"), MEMBERS, SAM)
    assert [o.id for o in b] == ["bolt", "builder"]


def test_an_offer_keeps_the_sigil_typed_and_groups_come_for_what_they_start() -> None:
    found = offered(Typing("mention", 0, 3, "!", "h"), MEMBERS, SAM)
    assert [o.insert for o in found] == ["@!here"]
    assert [o.insert for o in offered(Typing("mention", 0, 3, "~", "zed"), MEMBERS, SAM)] == [
        "@~zed"
    ]


def test_a_group_says_how_many_it_reaches_and_where() -> None:
    def said(*, in_task: bool, reach: Reach | None) -> list[str]:
        return [
            o.detail
            for o in offered(
                Typing("mention", 0, 1, "", ""), {}, None, in_task=in_task, reach=reach
            )
        ]

    assert said(in_task=True, reach=None) == ["group · in this task", "group · in the room"]
    assert said(in_task=False, reach=Reach(12, 12, in_task=False)) == [
        "group · 12 in the room",
        "group · 12 in the room",
    ]
    assert said(in_task=True, reach=Reach(3, 12, in_task=True)) == [
        "group · 3 in this task",
        "group · 12 in the room",
    ]


def test_you_are_left_out_whatever_the_case() -> None:
    found = offered(Typing("mention", 0, 1, "", ""), MEMBERS, Handle("SAM"))
    assert "sam" not in [o.id for o in found]


def test_no_more_than_eight_members_are_offered() -> None:
    many = {Handle(f"a{i}"): Member(Handle(f"a{i}"), MemberKind.AGENT) for i in range(12)}
    found = offered(Typing("mention", 0, 2, "", "a"), many, None)
    assert [o.id for o in found] == [f"a{i}" for i in sorted(range(12), key=str)][:8] + ["all"]


# ── What a pick puts in


@pytest.mark.parametrize(
    ("text", "cursor", "said", "after"),
    [
        ("hi @bu", 6, "hi @builder ", 12),
        ("hi @bu there", 6, "hi @builder there", 12),
        ("hi @bu.", 6, "hi @builder.", 11),
        ("hi @buil, ok", 5, "hi @builder, ok", 11),
    ],
)
def test_a_pick_replaces_the_word_and_spaces_it(
    text: str, cursor: int, said: str, after: int
) -> None:
    typing = typing_at(text, cursor)
    assert typing is not None
    assert put(text, typing, Offer("builder", "@builder", "@builder", "")) == (said, after)


# ── The draft's keys


class Members:
    """A session with a room of :data:`MEMBERS`, that keeps what it sends."""

    def __init__(self) -> None:
        self.handle = SAM
        self.sent: list[str] = []
        self.counted: list[Any] = []
        self.listed: list[str] = []
        #: Set to let the hub answer how many a group reaches.
        self.answer = threading.Event()
        self.answer.set()

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), tuple(MEMBERS.values()), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

    def reach(self, room: Any, episode: Any) -> Reach:  # noqa: ANN401
        self.counted.append(episode)
        self.answer.wait(5)
        return Reach(2, 4, in_task=episode is not None)

    def memories(self, room: Any) -> list[Listing]:  # noqa: ANN401
        self.listed.append("memories")
        return list(MEMORIES)

    def skills(self, room: Any) -> list[Skill]:  # noqa: ANN401
        self.listed.append("skills")
        return list(SKILLS)

    def send(self, room: Any, text: str, episode: Any) -> ev.Problem:  # noqa: ANN401
        self.sent.append(text)
        return ev.Problem("held for the test")


async def test_at_lists_the_members_and_tab_or_enter_puts_one_in() -> None:
    session = Members()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press(*"hi @b")
        assert composer.completions.open
        assert [o.id for o in composer.completions.found] == ["bolt", "builder"]
        await pilot.press("down", "tab")
        assert composer.draft.text == "hi @builder "
        assert not composer.completions.open
        await pilot.press(*"and @!z", "enter")
        assert composer.draft.text == "hi @builder and @!zed "
        assert session.sent == []
        # Closed, enter sends as it always does.
        await pilot.press("enter")
        await app.workers.wait_for_complete()
        assert session.sent == ["hi @builder and @!zed "]


async def test_esc_closes_the_list_until_the_mention_changes() -> None:
    session = Members()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press(*"@", "escape")
        assert not composer.completions.open
        assert composer.draft.has_focus
        # Typing more of it opens the list again, narrowed.
        await pilot.press("c")
        assert [o.id for o in composer.completions.found] == ["conductor"]
        # Closed again, enter sends what's there rather than picking.
        await pilot.press("escape", "enter")
        await app.workers.wait_for_complete()
        assert session.sent == ["@c"]


async def test_an_at_in_an_email_opens_no_list_and_the_arrows_move_the_cursor() -> None:
    app = MyceliumApp(Members(), ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press(*"ana@exa")
        assert not composer.completions.open
        await pilot.press("ctrl+j", *"x", "up")
        assert composer.draft.cursor_location[0] == 0


async def test_the_groups_reach_is_asked_once_each_time_the_list_opens() -> None:
    session = Members()
    session.answer.clear()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press("@", "h")
        # The list is drawn before the hub answers, as on a real hub.
        assert [o.detail for o in composer.completions.found] == ["group · in the room"]
        session.answer.set()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert session.counted == [None]
        assert [o.detail for o in composer.completions.found] == ["group · 2 in the room"]
        # Drawn so, not only known.
        assert "2 in the room" in str(composer.completions.get_option_at_index(0).prompt)
        # Typing on doesn't ask again; a new mention does.
        await pilot.press("e", "space", "@")
        await app.workers.wait_for_complete()
        assert session.counted == [None, None]


def test_the_reach_is_the_hubs_count_for_who_writes_where() -> None:
    import httpx  # noqa: PLC0415 - only this test talks to a hub

    from mycelium.tui.shots import camera  # noqa: PLC0415

    asked: list[httpx.QueryParams] = []

    def hub(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.params)
        assert request.url.path == f"/api/rooms/{ROOM}/mentions/groups"
        one = {"handle": "ada", "kind": "agent"}
        return httpx.Response(
            200,
            json={
                "here": {"count": 1, "members": [one]},
                "all": {"count": 3, "members": [one] * 3},
            },
        )

    session = camera.session("http://hub", httpx.MockTransport(hub))
    assert session.reach(ROOM, None) == Reach(1, 3, in_task=False)
    assert session.reach(ROOM, Episode("e-1")) == Reach(1, 3, in_task=True)
    assert asked[0]["sender"] == camera.PERSON
    assert "episode" not in asked[0]
    assert asked[1]["episode"] == "e-1"


# ── References: [[ for a memory, / for a skill


@pytest.mark.parametrize(
    ("text", "kind", "query"),
    [
        ("see [[", "memory", ""),
        ("see [[Work/add", "memory", "work/add"),
        ("x[[dec", "memory", "dec"),
        ("/", "skill", ""),
        ("try /rev", "skill", "rev"),
    ],
)
def test_a_reference_is_typed_where_one_opens(text: str, kind: str, query: str) -> None:
    typing = at_end(text)
    assert typing is not None
    assert (typing.kind, typing.query) == (kind, query)


@pytest.mark.parametrize(
    "text", ["and/or", "src/mycelium", "```\n[[work", "```\n/rev", "`[[a` b", "[[a]] b"]
)
def test_a_slash_in_a_word_or_code_and_a_closed_link_open_nothing(text: str) -> None:
    assert at_end(text) is None


def test_a_closed_link_counts_whole_when_the_cursor_is_inside_it() -> None:
    text = "see [[work/add]] now"
    typing = typing_at(text, text.index("add"))
    assert typing is not None
    assert typing == Typing("memory", 4, 16, "", "work/add")
    picked = Offer("work/add-strcase-pin", "[[work/add-strcase-pin]]", "", "")
    assert put(text, typing, picked) == ("see [[work/add-strcase-pin]] now", 29)


def test_memories_match_anywhere_in_their_key_and_skills_from_their_start() -> None:
    found = references.memories(Typing("memory", 0, 2, "", "strcase"), MEMORIES)
    assert [(o.insert, o.detail) for o in found] == [
        ("[[work/add-strcase-pin]]", "Add the strcase-utils pin"),
        ("[[decisions/strcase-pin-version]]", "memory"),
    ]
    found = references.skills(Typing("skill", 0, 1, "", "re"), SKILLS)
    assert [(o.insert, o.detail) for o in found] == [
        ("/review", "How to review a pull request"),
        ("/release", "skill"),
    ]
    assert references.skills(Typing("skill", 0, 1, "", "view"), SKILLS) == []


async def test_brackets_and_a_slash_list_the_rooms_memories_and_skills() -> None:
    session = Members()
    app = MyceliumApp(session, ROOM, clock=lambda: T0)  # ty: ignore[invalid-argument-type]
    async with app.run_test() as pilot:
        await pilot.pause()
        composer = app.window.composer
        await pilot.press(*"see [[", *"this")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert [o.id for o in composer.completions.found] == ["status/this-week"]
        await pilot.press("tab")
        assert composer.draft.text == "see [[status/this-week]] "
        await pilot.press(*"then /tri")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("enter")
        assert composer.draft.text == "see [[status/this-week]] then /triage "
        assert session.sent == []
        # Read once each time a list opens, not on every key.
        assert session.listed == ["memories", "skills"]


def test_skills_are_the_hubs_with_the_first_line_of_what_each_is_for() -> None:
    import httpx  # noqa: PLC0415 - only this test talks to a hub

    from mycelium.tui.shots import camera  # noqa: PLC0415

    def hub(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/api/rooms/{ROOM}/skills"
        skill = {
            "name": "review",
            "version": 1,
            "description": "\nHow to review\nmore",
            "body": "",
            "created_by": "ada",
            "tags": [],
            "created_at": "2026-08-28T17:00:00Z",
            "updated_at": "2026-08-28T17:00:00Z",
        }
        return httpx.Response(200, json={"skills": [skill], "total": 1})

    session = camera.session("http://hub", httpx.MockTransport(hub))
    assert session.skills(ROOM) == [Skill("review", "How to review")]
