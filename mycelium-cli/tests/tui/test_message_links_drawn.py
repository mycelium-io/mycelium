# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the chat draws for each link a message's text names, what its Enter
menu offers for it, and how the room keeps the memory keys a bare key links by."""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.console import Console
from rich.style import Style

from mycelium.tui.app import MyceliumApp
from mycelium.tui.render.markdown import Context, render
from mycelium.tui.render.palette import DARK
from mycelium.tui.shots import camera
from mycelium.tui.shots.recorded import Replay
from mycelium.tui.shots.scenes import ROOMS
from mycelium.tui.state import events as ev
from mycelium.tui.state.message_menu import Points, targets
from mycelium.tui.state.model import MemoryKey, RoomSettings
from mycelium.tui.state.room import RoomState, reduce
from mycelium.tui.ui.screens.message import MessageScreen
from tests.tui.conftest import ROOM, said
from tests.tui.test_snapshots import RECORDED

if TYPE_CHECKING:
    from typing import Any

    import pytest

EPISODE = f"urn:mycelium:episode:{ROOM}:251c83d6"
THREADS = {"251c83d6": (EPISODE, "Retry captures")}
TRACKER = {"tracker": "https://tracker.example.com/issue/{id}"}
KEYS = frozenset({"releases/v3.2.2"})


def styled(text: str, **known: Any) -> list[tuple[str, Style]]:  # noqa: ANN401
    """Each run of the first line, with its style."""
    ctx = Context(DARK, THREADS, KEYS, TRACKER, **known)
    console = Console(width=100, color_system="truecolor")
    line = console.render_lines(render(text, ctx), console.options.update_width(100))[0]
    return [(s.text, s.style or Style()) for s in line if s.text.strip()]


def style_of(text: str, words: str) -> Style:
    return next(style for said, style in styled(text) if said.strip() == words)


def drawn(text: str) -> str:
    return "".join(said for said, _ in styled(text))


def test_a_web_address_is_a_link_the_terminal_follows() -> None:
    style = style_of("see https://x.example/a/b, then", "https://x.example/a/b")
    assert (style.link, style.underline, style.color) == (
        "https://x.example/a/b",
        True,
        Style(color=DARK.accent).color,
    )
    assert style_of("or www.example.com.", "www.example.com").link == "https://www.example.com"


def test_a_reference_links_where_the_persons_links_say() -> None:
    style = style_of("see tracker:1229 now", "tracker:1229")
    assert style.link == "https://tracker.example.com/issue/1229"


def test_an_address_with_no_host_stays_text() -> None:
    assert all(style.link is None for _, style in styled("see https://."))


def test_a_reference_whose_address_isnt_web_stays_text() -> None:
    ctx = Context(DARK, addresses={"tracker": "javascript:{id}"})
    console = Console(width=60, color_system="truecolor")
    line = console.render_lines(render("see tracker:1", ctx), console.options.update_width(60))[0]
    assert not any(s.style and s.style.link for s in line)


def test_a_memory_key_the_room_has_is_a_chip_and_any_other_is_text() -> None:
    assert " releases/v3.2.2 " in drawn("notes in releases/v3.2.2.")
    assert style_of("notes in releases/v3.2.2.", "releases/v3.2.2").bgcolor is not None
    assert style_of("notes in releases/v3.2.3 now", "notes in releases/v3.2.3 now").bgcolor is None


def test_an_email_and_a_path_stay_text() -> None:
    for text in ("mail julia@example.com", "at build/x.html", "open file:///a/b.html"):
        assert all(style.link is None and not style.underline for _, style in styled(text)), text


def test_only_a_mention_keeps_its_look_inside_a_link() -> None:
    runs = styled("[see @bob and releases/v3.2.2 and /task](https://x.example)")
    assert all(style.link == "https://x.example" for _, style in runs)
    assert all(style.bgcolor is None for _, style in runs)
    assert next(style for said, style in runs if said == "@bob").bold


def test_a_code_span_that_is_one_key_or_thread_links_and_any_other_doesnt() -> None:
    assert style_of("in `releases/v3.2.2` now", "releases/v3.2.2").bgcolor is not None
    assert "251c83d6 ↗ Retry captures" in drawn("as `251c83d6` said")
    assert "↗" not in drawn("run `board resolve 251c83d6`")
    assert style_of("see `[[decisions/db]]`", "[[decisions/db]]").bgcolor is None
    # Inside a link's words, code stays code.
    in_link = styled("[see `releases/v3.2.2`](https://x.example)")
    assert all(style.bgcolor is None for _, style in in_link)


def test_the_menu_offers_every_kind_once_in_order() -> None:
    text = (
        "see `releases/v3.2.2`, myc://decisions/db and /deploy; mail julia@example.com "
        "about build/x.html and file:///home/x/a%20b.html, then www.example.com"
    )
    found = targets(text, THREADS, memory_keys=KEYS)
    assert [(t.points, t.value, t.lit) for t in found] == [
        (Points.MEMORY, "releases/v3.2.2", "releases/v3.2.2"),
        (Points.MEMORY, "decisions/db", "decisions/db"),
        (Points.MEMORY, "skills/deploy", "/deploy"),
        (Points.EMAIL, "julia@example.com", "julia@example.com"),
        (Points.PATH, "build/x.html", "build/x.html"),
        (Points.PATH, "/home/x/a b.html", "file:///home/x/a%20b.html"),
        (Points.WEB, "https://www.example.com", "www.example.com"),
    ]


def test_the_menu_offers_nothing_for_prose_slashes_or_a_file_elsewhere() -> None:
    assert targets("an orb/bead and/or releases/v3.2.2, at file://other/a.html") == []


class Room:
    handle = None

    def __init__(self, text: str) -> None:
        self.text = text

    def load(self, room: Any) -> ev.Loaded:  # noqa: ANN401
        entries = (said("a", 1, "ana", self.text),)
        return ev.Loaded(
            room,
            entries,
            (),
            (),
            (),
            RoomSettings(),
            memory_keys=frozenset({MemoryKey("releases/v3.2.2")}),
        )

    def waiting(self, room: Any) -> None:  # noqa: ANN401
        return None


async def test_enter_copies_an_email_or_a_path(monkeypatch: pytest.MonkeyPatch) -> None:
    tui = MyceliumApp(Room("mail julia@example.com about ~/code/x"), ROOM, addresses=dict)  # ty: ignore[invalid-argument-type]
    copied: list[str] = []
    monkeypatch.setattr(tui, "copy_to_clipboard", copied.append)
    async with tui.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        await pilot.press("up", "enter")
        await pilot.pause()
        assert isinstance(tui.screen, MessageScreen)
        await pilot.press("enter")
        await pilot.pause()
        await pilot.press("up", "enter")
        await pilot.pause()
        await pilot.press("down", "enter")
        await pilot.pause()
        assert copied == ["julia@example.com", "~/code/x"]
        assert tui.state.told == "Copied ~/code/x."


async def test_a_key_the_room_has_is_offered_from_the_menu() -> None:
    tui = MyceliumApp(Room("notes in releases/v3.2.2."), ROOM, addresses=lambda: TRACKER)  # ty: ignore[invalid-argument-type]
    async with tui.run_test(size=(100, 30)) as pilot:
        await pilot.pause()
        # The chat draws with the room's keys and the person's [links].
        view = next(v for v in tui.window.timeline.views if str(getattr(v.row, "id", "")) == "a")
        assert (view.look.memory_keys, view.look.addresses) == ({"releases/v3.2.2"}, TRACKER)
        await pilot.press("up", "enter")
        await pilot.pause()
        assert isinstance(tui.screen, MessageScreen)
        assert [t.value for t in tui.screen.targets] == ["releases/v3.2.2"]


def test_the_room_is_read_with_every_memorys_key() -> None:
    room = ROOMS[0]
    session = camera.session("http://recorded", Replay.for_scene(RECORDED, room))
    loaded = session.load(room)
    listed = session.memories(room)
    assert isinstance(loaded, ev.Loaded)
    assert not isinstance(listed, ev.Problem)
    assert loaded.memory_keys
    assert loaded.memory_keys == {listing.key for listing in listed}


def test_the_room_keeps_its_memory_keys_and_adds_each_one_written() -> None:
    keys = frozenset({MemoryKey("a/b")})
    state = reduce(
        RoomState(ROOM), ev.Loaded(ROOM, (), (), (), (), RoomSettings(), memory_keys=keys)
    )
    assert state.memory_keys == keys
    written = reduce(state, ev.MemoryChanged(MemoryKey("c/d")))
    assert written.memory_keys == {"a/b", "c/d"}
    assert reduce(written, ev.MemoryChanged(MemoryKey("c/d"))) is written
    assert reduce(written, ev.MemoryChanged(None)) is written
