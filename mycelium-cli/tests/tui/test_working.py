# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Who is working, on a line over the composer as in the app: the app's
spore (``contracts/responding-mark.json``), those working where you are on
one row, and each other thread on its own row that opens it."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from rich.color import Color
from rich.style import Style

from mycelium.tui.data import frames
from mycelium.tui.render import working as drawn
from mycelium.tui.render.palette import DARK
from mycelium.tui.render.status import Here, line
from mycelium.tui.state import events as ev
from mycelium.tui.state.model import Activity, Episode, Handle
from mycelium.tui.state.working import Elsewhere, Working, names, working
from tests.tui.conftest import ROOM, T0
from tests.tui.test_up_into_chat import app

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "responding-mark.json").read_text("utf-8")
)
PAY = Episode("urn:mycelium:episode:acme:pay")


def busy(handle: str, episode: Episode | None = None, minutes: int = 0) -> Activity:
    since = T0 + timedelta(minutes=minutes)
    return Activity(Handle(handle), episode, since, since + timedelta(minutes=5))


def test_the_spore_is_the_apps() -> None:
    assert list(drawn.FRAMES) == CONTRACT["frames"]
    assert CONTRACT["still"] == drawn.STILL
    assert CONTRACT["frame_ms"] == drawn.FRAME_MS
    assert CONTRACT["sweep_s"] == drawn.SWEEP_S


def test_names_two_then_how_many_more() -> None:
    assert names([Handle("a")]) == "@a"
    assert names([Handle("a"), Handle("b")]) == "@a and @b"
    assert names([Handle("a"), Handle("b"), Handle("c")]) == "@a, @b and 1 other"
    assert names([Handle(h) for h in "abcd"]) == "@a, @b and 2 others"


def test_split_by_where_they_are() -> None:
    def title(e: Episode | None) -> str:
        return "Pay" if e == PAY else "#acme"

    acts = [busy("ana"), busy("bo", PAY, 1), busy("cy", PAY, 2)]
    in_room = working(acts, None, title)
    assert in_room.here == ("ana",)
    assert in_room.elsewhere == (Elsewhere(PAY, "Pay", (Handle("bo"), Handle("cy"))),)
    in_pay = working(acts, PAY, title)
    assert in_pay.here == ("bo", "cy")
    assert in_pay.elsewhere == (Elsewhere(None, "#acme", (Handle("ana"),)),)
    assert not working([], None, title)


def test_the_rooms_own_episode_is_the_chat() -> None:
    raw = {"type": "agent_activity", "handle": "bo", "state": "responding"}
    live = frames.frame({**raw, "episode": f"urn:mycelium:episode:{ROOM}:live"}, ROOM, T0)
    assert isinstance(live, ev.Working) and live.activity.episode is None
    thread = frames.frame({**raw, "episode": str(PAY)}, ROOM, T0)
    assert isinstance(thread, ev.Working) and thread.activity.episode == PAY


def test_the_line_says_who_and_where() -> None:
    there = Working((Handle("ana"),), (Elsewhere(PAY, "Pay", (Handle("bo"), Handle("cy"))),))
    text = drawn.lines(there, 3, DARK)
    assert text.plain == "∘ @ana is working…\n✺ @bo and @cy are working in Pay"
    assert drawn.lines(there, None, DARK).plain.startswith("• @ana")


def test_the_light_crosses_the_words() -> None:
    words = "@ana is working…"

    def colors(seconds: float | None) -> list[tuple[int, int, int]]:
        """Each character's color, or the whole line's when it's one style."""
        text = drawn.sweep(words, seconds, DARK)
        styles = [s.style for s in text.spans] or [text.style]
        out = []
        for style in styles:
            assert isinstance(style, Style)
            assert style.color is not None
            out.append(tuple(style.color.get_truecolor()))
        return out

    def lit(seconds: float) -> int:
        """Where the words are brightest."""
        shades = colors(seconds)
        return max(range(len(shades)), key=lambda i: sum(shades[i]))

    # Left to right, as in the app.
    assert lit(0.30) < lit(0.48) < lit(0.66)
    # Dim all over once it's gone past, and when held still.
    dim = tuple(Color.parse(DARK.dim).get_truecolor())
    assert set(colors(1.5)) == {dim}
    assert colors(None) == [dim]


def test_the_status_line_no_longer_says_working() -> None:
    assert "working" not in line(Here(ROOM, None), DARK).plain


async def test_it_shows_over_the_composer_steps_and_goes() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        shown = tui.window.working
        assert not shown.display
        tui.dispatch(ev.Working(busy("ana")))
        await pilot.pause()
        assert shown.display
        assert shown.region.bottom <= tui.window.composer.region.y
        assert "@ana is working…" in str(shown.render())
        assert tui.window.composer.has_class("-under-working")
        before = shown.step
        await pilot.pause(0.4)
        assert shown.step > before
        tui.dispatch(ev.Done(Handle("ana")))
        await pilot.pause()
        assert not shown.display
        assert shown.timer is None
        assert not tui.window.composer.has_class("-under-working")


async def test_one_row_takes_the_blank_row_and_the_chat_stays() -> None:
    tui = app()
    async with tui.run_test() as pilot:
        await pilot.pause()
        timeline = tui.window.timeline.region
        tui.dispatch(ev.Working(busy("ana")))
        await pilot.pause()
        assert tui.window.timeline.region == timeline


async def test_a_click_on_another_threads_row_opens_it() -> None:
    tui = app()
    opened: list[Episode] = []
    async with tui.run_test() as pilot:
        await pilot.pause()
        tui.go_to_thread = opened.append  # ty: ignore[invalid-assignment]
        tui.dispatch(ev.Working(busy("ana")))
        tui.dispatch(ev.Working(busy("bo", PAY)))
        await pilot.pause()
        shown = tui.window.working
        # The first row is those working here: nothing to open.
        await pilot.click(shown, offset=(5, 0))
        await pilot.pause()
        assert opened == []
        await pilot.click(shown, offset=(5, 1))
        await pilot.pause()
    assert opened == [PAY]
