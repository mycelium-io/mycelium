# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``@`` completion in the composer: when a mention is being typed, who it
could be, what a pick puts in, and the draft's keys while the list is open."""

from __future__ import annotations

from typing import Any

import pytest

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state import events as ev
from mycelium.tui.state.mentioning import Offer, Typing, offered, put, rank, typing_at
from mycelium.tui.state.model import Handle, Member, MemberKind, RoomSettings
from tests.tui.conftest import ROOM, T0

SAM = Handle("sam")
MEMBERS = {
    SAM: Member(SAM, MemberKind.PERSON),
    Handle("zed"): Member(Handle("zed"), MemberKind.PERSON),
    Handle("builder"): Member(Handle("builder"), MemberKind.AGENT, owner=Handle("zed")),
    Handle("bolt"): Member(Handle("bolt"), MemberKind.PERSON),
    Handle("conductor"): Member(Handle("conductor"), MemberKind.ENGINE),
}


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
    assert typing == Typing(3, 12, "~", "builder")


# ── Who it could be


def test_a_match_ranks_by_start_then_inside_then_letters_in_order() -> None:
    assert rank("bu", "builder") == 0
    assert rank("ild", "builder") == 1
    assert rank("bdr", "builder") == 2
    assert rank("x", "builder") is None
    assert rank("", "anyone") == 0


def test_offers_are_best_first_then_people_then_agents_then_engines_never_you() -> None:
    every = offered(Typing(0, 1, "", ""), MEMBERS, SAM)
    assert [o.handle for o in every] == ["bolt", "zed", "builder", "conductor", "here", "all"]
    assert [o.detail for o in every] == [
        "person",
        "person",
        "agent · @zed's",
        "engine",
        "group",
        "group",
    ]
    b = offered(Typing(0, 2, "", "b"), MEMBERS, SAM)
    assert [o.handle for o in b] == ["bolt", "builder"]


def test_an_offer_keeps_the_sigil_typed_and_groups_come_for_what_they_start() -> None:
    found = offered(Typing(0, 3, "!", "h"), MEMBERS, SAM)
    assert [o.insert for o in found] == ["@!here"]
    assert [o.insert for o in offered(Typing(0, 3, "~", "zed"), MEMBERS, SAM)] == ["@~zed"]


def test_no_more_than_eight_members_are_offered() -> None:
    many = {Handle(f"a{i}"): Member(Handle(f"a{i}"), MemberKind.AGENT) for i in range(12)}
    found = offered(Typing(0, 2, "", "a"), many, None)
    assert [o.handle for o in found] == [f"a{i}" for i in sorted(range(12), key=str)][:8] + ["all"]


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
    assert put(text, typing, Offer("builder", "@builder", "")) == (said, after)


# ── The draft's keys


class Members:
    """A session with a room of :data:`MEMBERS`, that keeps what it sends."""

    def __init__(self) -> None:
        self.handle = SAM
        self.sent: list[str] = []

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        return ev.Loaded(room, (), tuple(MEMBERS.values()), (), (), RoomSettings(), ())

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None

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
        assert composer.mentions.open
        assert [o.handle for o in composer.mentions.found] == ["bolt", "builder"]
        await pilot.press("down", "tab")
        assert composer.draft.text == "hi @builder "
        assert not composer.mentions.open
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
        assert not composer.mentions.open
        assert composer.draft.has_focus
        # Typing more of it opens the list again, narrowed.
        await pilot.press("c")
        assert [o.handle for o in composer.mentions.found] == ["conductor"]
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
        assert not composer.mentions.open
        await pilot.press("ctrl+j", *"x", "up")
        assert composer.draft.cursor_location[0] == 0
