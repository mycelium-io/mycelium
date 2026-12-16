# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The memory peek: what's read for a page, how pages stack in the peek, and
what a page is drawn as; and the picker every list is chosen from."""

from __future__ import annotations

from datetime import datetime, timedelta

from mycelium.tui import choices
from mycelium.tui.data import frames, pages, reads
from mycelium.tui.peeks import _is_open
from mycelium.tui.render import memory as drawn
from mycelium.tui.render.palette import DARK
from mycelium.tui.state import events as ev
from mycelium.tui.state.memory import Link, Listing, Page
from mycelium.tui.state.model import Handle, MemoryKey, RoomListing, RoomName
from mycelium.tui.state.navigation import Peek, Trail
from mycelium.tui.state.pick import Choice, narrow
from mycelium.tui.state.room import RoomState, reduce
from mycelium_backend_client.models import MemoryLinksRead, MemoryRead, MemorySummaryRead, RoomRead
from tests.tui.conftest import ROOM, T0

GOAL, BRIEF = MemoryKey("context/goal"), MemoryKey("context/briefing")


def summary(key: str, title: str, minutes_ago: int, by: str = "ada") -> MemorySummaryRead:
    at = (T0 - timedelta(minutes=minutes_ago)).isoformat()
    return MemorySummaryRead.from_dict(
        {
            "key": key,
            "title": title,
            "created_by": by,
            "version": 1,
            "created_at": at,
            "updated_at": at,
        }
    )


def memory(value: object, **more: object) -> MemoryRead:
    at = T0.isoformat()
    return MemoryRead.from_dict(
        {
            "id": "00000000-0000-0000-0000-000000000001",
            "room_name": ROOM,
            "key": "decisions/launch",
            "value": value,
            "created_by": "@ada",
            "version": 3,
            "created_at": at,
            "updated_at": at,
            **more,
        }
    )


def link(target: str, **more: object) -> dict:
    return {
        "target": target,
        "kind": "wikilink",
        "anchor": None,
        "label": None,
        "relation": None,
        "raw": f"[[{target}]]",
        "source": "decisions/launch",
        "resolved": True,
        "error": None,
        **more,
    }


def page(**more: object) -> Page:
    fields = {"key": GOAL, "text": "Ship it.", "version": 2, "by": Handle("ada"), "updated_at": T0}
    return Page(**{**fields, **more})  # ty: ignore[invalid-argument-type]


# ── Reads


def test_the_listing_is_newest_first_by_whoever_wrote_last() -> None:
    listed = pages.listings([summary("a", "Old", 30), summary("b", "New", 1, by="@bo")])
    assert [m.key for m in listed] == ["b", "a"]
    assert listed[0].by == "bo"
    # What /memory sends back, so a write replaces only what the list showed.
    assert [m.version for m in listed] == [1, 1]


def test_a_page_says_its_text_or_its_value() -> None:
    assert pages.text_of(memory("plain words")) == "plain words"
    assert pages.text_of(memory({"a": 1}, content_text="as written")) == "as written"
    assert pages.text_of(memory({"a": 1})) == '```json\n{\n  "a": 1\n}\n```'


def test_links_say_where_they_go_and_why_one_goes_nowhere() -> None:
    links = MemoryLinksRead.from_dict(
        {
            "key": "decisions/launch",
            "outbound": [
                link("context/goal", anchor="why", relation="depends-on"),
                link("work/gone", resolved=False, error="not_found"),
            ],
            "backlinks": [link("decisions/launch", source="context/briefing")],
        }
    )
    got = pages.page(memory("x", tags=["launch"]), links)
    assert got.by == "ada"
    assert got.tags == ("launch",)
    assert got.outbound == (
        Link(GOAL, "context/goal#why", "depends-on"),
        Link(MemoryKey("work/gone"), "work/gone", "wikilink", "no such memory"),
    )
    assert got.backlinks == (Link(BRIEF, "context/briefing", "wikilink"),)


def test_a_page_whose_links_did_not_come_has_none() -> None:
    got = pages.page(memory("x"), None)
    assert (got.outbound, got.backlinks) == ((), ())


# ── Pages in the peek


def test_pages_stack_and_esc_goes_back_one_then_closes() -> None:
    trail = Trail.at(ROOM).reading(BRIEF).reading(GOAL)
    assert trail.peek is Peek.MEMORY
    assert trail.page == GOAL
    assert trail.reading(GOAL) == trail
    back = trail.page_back()
    assert back.page == BRIEF
    assert back.page_back().peek is None


def test_the_board_drops_the_pages_and_a_room_switch_drops_the_page() -> None:
    trail = Trail.at(ROOM).reading(GOAL)
    assert trail.toggle(Peek.BOARD).pages == ()
    assert Trail.at(RoomName("elsewhere"), peek=trail.peek).peek is None
    assert Trail.at(RoomName("elsewhere"), peek=Peek.BOARD).peek is Peek.BOARD


def test_a_read_page_is_kept_for_its_room_only() -> None:
    state = reduce(RoomState(ROOM), ev.PageLoaded(ROOM, page()))
    assert state.pages[GOAL].text == "Ship it."
    assert reduce(state, ev.PageLoaded(RoomName("elsewhere"), page(text="no"))) is state


def test_a_write_moves_the_open_page_only_if_it_is_that_memory() -> None:
    trail = Trail.at(ROOM).reading(GOAL)
    assert _is_open(trail, GOAL)
    assert _is_open(trail, None)
    assert not _is_open(trail, BRIEF)
    assert not _is_open(Trail.at(ROOM), GOAL)


def test_a_memory_write_frame_says_which_memory() -> None:
    frame = {"message_type": "memory_changed", "key": "context/goal"}
    assert frames.frame(frame, ROOM, T0) == ev.MemoryChanged(GOAL)


# ── Drawn


def test_a_page_is_its_head_text_and_link_rows() -> None:
    shown = page(
        outbound=(
            Link(BRIEF, "context/briefing", "wikilink"),
            Link(MemoryKey("x"), "x", "wikilink", "no such memory"),
        ),
        backlinks=(Link(MemoryKey("status/week"), "status/week", "wikilink"),),
    )
    lines = drawn.lines(shown, DARK, T0 + timedelta(hours=2))
    rows = [line for line in lines if line.selectable]
    assert [r.memory for r in rows] == [BRIEF, None, MemoryKey("status/week")]
    assert [r.names for r in rows] == [BRIEF, MemoryKey("x"), MemoryKey("status/week")]
    assert drawn.facts(shown, DARK, T0 + timedelta(hours=2)).plain == "v2 · @ada · 2h"


def test_the_head_says_esc_goes_back_on_a_followed_page() -> None:
    def head(*, deeper: bool) -> str:
        from rich.console import Console

        console = Console(width=60, record=True)
        console.print(drawn.lines(page(), DARK, T0, deeper=deeper)[0].drawn)
        return console.export_text()

    assert "esc close" in head(deeper=False)
    assert "esc back" in head(deeper=True)


# ── Picking


def test_every_word_narrows_the_list_in_label_or_detail() -> None:
    choices = [
        Choice("a", "Pin strcase-utils", "work/pin-strcase-utils"),
        Choice("b", "Goal", "context/goal"),
    ]
    assert narrow(choices, "") == choices
    assert narrow(choices, "strcase WORK") == choices[:1]
    assert narrow(choices, "strcase goal") == []


def test_the_room_picker_says_which_room_is_private_and_which_is_here() -> None:
    listed = [RoomListing(ROOM, private=False), RoomListing(RoomName("mine"), private=True)]
    assert choices.room_choices(listed, ROOM) == [
        Choice(ROOM, ROOM, "here"),
        Choice("mine", "mine", "private"),
    ]


def test_rooms_are_listed_the_one_active_last_first() -> None:
    def room(name: str, made: datetime, active: datetime | None) -> RoomRead:
        return RoomRead(
            id=0, name=name, is_public=name != "mine", created_at=made, last_activity=active
        )

    listed = reads.recent_rooms(
        [
            room("alpha", T0 - timedelta(days=9), T0 - timedelta(days=2)),
            # Never active: when it was made, given without a zone, stands in.
            room("fresh", (T0 - timedelta(hours=1)).replace(tzinfo=None), None),
            room("mine", T0 - timedelta(days=9), T0 - timedelta(minutes=5)),
            room("beta", T0 - timedelta(days=9), T0 - timedelta(days=2)),
        ]
    )
    assert [r.name for r in listed] == ["mine", "fresh", "alpha", "beta"]
    assert choices.room_choices(listed, RoomName("fresh"), T0) == [
        Choice("mine", "mine", "private  5m"),
        Choice("fresh", "fresh", "here  1h"),
        Choice("alpha", "alpha", "2d"),
        Choice("beta", "beta", "2d"),
    ]


def test_the_memory_picker_lists_titles_with_their_keys() -> None:
    listed = [Listing(GOAL, "The goal", T0, None), Listing(BRIEF, BRIEF, T0, None)]
    assert choices.memory_choices(listed) == [Choice(GOAL, "The goal", GOAL), Choice(BRIEF, BRIEF)]
