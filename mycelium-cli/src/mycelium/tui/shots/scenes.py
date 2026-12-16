# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the camera shoots: each scene opens a room at a size and theme and
does what a person would (open a thread, write a long draft, press ``?``).

The same scenes are the screenshots and the snapshot tests, so a change to how
the TUI looks shows up in both.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from textual.pilot import Pilot

from mycelium.tui.app import MyceliumApp
from mycelium.tui.state.model import MemoryKey, RoomName

#: The rooms a recording reads: a busy one, and one where nothing's been said.
ROOMS = (RoomName("dependencies"), RoomName("scratch"), RoomName("timetable"))

#: A page that links both ways, one of its links to nothing.
PAGE = "decisions/release-cooldown"
#: A review whose blocks ran: a file tree and a passing test run.
REVIEW = "reviews/npm-ci-switch"
#: A review with a failed test run and a block that hasn't run yet.
FAILED_REVIEW = "reviews/ignore-scripts-fix"
#: A review with a log, a diff and an excerpt of a file.
GIT_REVIEW = "reviews/lockfile-pin"
#: A review with checks and follow-ups, one of each acted on.
CHECKS_REVIEW = "reviews/token-rotation"

Step = Callable[[MyceliumApp, Pilot], Awaitable[None]]


@dataclass(frozen=True)
class Scene:
    name: str
    room: RoomName = ROOMS[0]
    size: tuple[int, int] = (120, 36)
    dark: bool = True
    steps: tuple[Step, ...] = ()
    #: The opening sweep, held on this frame; None for none.
    opening: int | None = None


def typing(text: str) -> Step:
    """Type ``text`` key by key, ctrl+j between its lines."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        del app
        for i, line in enumerate(text.split("\n")):
            if i:
                await pilot.press("ctrl+j")
            if line:
                await pilot.press(*line)

    return step


def pasting(text: str) -> Step:
    """Put ``text`` in the draft at once, as a paste does."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        app.window.composer.draft.insert(text)
        await pilot.pause()

    return step


def keys(*pressed: str) -> Step:
    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        del app
        await pilot.press(*pressed)

    return step


async def settling(app: MyceliumApp, pilot: Pilot) -> None:
    """Wait until the chat has stopped moving: the signature over the draft
    narrows it, and it scrolls back to its end over a few frames, so a shot
    taken sooner catches its scrollbar on the way."""
    timeline = app.window.timeline

    def where() -> tuple[float, float, int]:
        return (timeline.scroll_y, timeline.max_scroll_y, timeline.size.height)

    still = 0
    last = where()
    while still < 5:  # noqa: PLR2004 - frames in a row without a move
        await pilot.pause(0.02)
        now = where()
        still = still + 1 if now == last else 0
        last = now


def sending_command(text: str) -> Step:
    """Send ``text``, a command that asks first, and wait for its question."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until
        from mycelium.tui.ui.screens.confirm import ConfirmScreen

        app.window.composer.draft.insert(text)
        # Behind the question the room isn't drawn again: settle it first.
        await settling(app, pilot)
        await pilot.press("enter")
        await until(pilot, lambda: isinstance(app.screen, ConfirmScreen))

    return step


def message_menu(starting: str, *pressed: str) -> Step:
    """Enter on the message that starts with ``starting``, then ``pressed``
    in its menu."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until
        from mycelium.tui.state.model import Said
        from mycelium.tui.ui.screens.message import MessageScreen

        said = next(
            e for e in app.state.entries if isinstance(e, Said) and e.text.startswith(starting)
        )
        app.land_on(said.id)
        await settling(app, pilot)
        await pilot.press("enter")
        await until(pilot, lambda: isinstance(app.screen, MessageScreen))
        await pilot.press(*pressed)
        await pilot.pause()

    return step


def status_menu(titled: str, *pressed: str) -> Step:
    """Enter on the notice whose task's title starts with ``titled``, then
    ``pressed`` in its menu."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until
        from mycelium.tui.state.model import Notice
        from mycelium.tui.ui.screens.message import MessageScreen

        notice = next(
            e
            for e in app.state.entries
            if isinstance(e, Notice) and (e.title or "").startswith(titled)
        )
        app.land_on(notice.id)
        await settling(app, pilot)
        await pilot.press("enter")
        await until(pilot, lambda: isinstance(app.screen, MessageScreen))
        await pilot.press(*pressed)
        await pilot.pause()

    return step


def working(*who: tuple[str, str | None]) -> Step:
    """Each ``(handle, thread title or None for the chat)`` starts a turn, as
    the hub's ``agent_activity`` frame says, and the spore holds still on a
    frame so the shot reads the same every run."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from datetime import timedelta

        from mycelium.tui.state import events as ev
        from mycelium.tui.state.model import Activity, Handle

        now = app.clock()
        for handle, title in who:
            episode = (
                None
                if title is None
                else next(e for e, n in app.state.names.items() if n.title == title)
            )
            app.dispatch(
                ev.Working(Activity(Handle(handle), episode, now, now + timedelta(minutes=5)))
            )
        # The light halfway across the first row.
        app.window.working.hold(STILL_AT)
        await settling(app, pilot)

    return step


#: The frame a held spore shows in a shot: the light halfway across the words.
STILL_AT = 4


def heard_live(*raws: dict[str, object]) -> Step:
    """Each frame as the hub sends it on the live stream, read the way the
    feed reads one (:mod:`...data.feed`), a minute apart from now."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from datetime import timedelta

        from mycelium.tui.data import clean, frames
        from mycelium.tui.state import events as ev

        for i, raw in enumerate(raws):
            when = app.clock() + timedelta(minutes=i + 1)
            framed = frames.frame({**raw, "created_at": when.isoformat()}, app.state.room, when)
            assert framed is not None, raw  # noqa: S101 - a scene's own frames
            event = framed if isinstance(framed, ev.Event) else ev.Arrived(framed)
            app.heard(app.state.room, clean.scrub(event))
        await settling(app, pilot)

    return step


def saved_live(ident: str, key: str, by: str, content: str) -> dict[str, object]:
    """A memory made, as the hub records a write over no version
    (``routes/memory.py``)."""
    import json

    data = {"key": key, "content": content, "version": 1, "base_version": None, "updated_by": by}
    return {
        "id": ident,
        "sender_handle": "system",
        "message_type": "envelope_knowledge",
        "content": json.dumps({"envelope": {"payload": {"data": data}}}),
    }


def left_live(ident: str, handle: str) -> dict[str, object]:
    """A member leaving, as the hub raises it (``routes/sessions.py``)."""
    return {
        "id": ident,
        "message_type": "coordination_leave",
        "agent_handle": handle,
        "sender_handle": "system",
    }


#: What the room's chat-events shows by default, beyond what's said: a new
#: memory and a file added, and a member leaving (off by default, so unseen).
CHAT_EVENTS = (
    saved_live("k1", "context/cooldown-window", "auditor", "# Cooldown window\nSeven days."),
    saved_live("k2", "uploads/lockfile-diff.png", "updater", ""),
    left_live("l1", "researcher"),
)


def opening_thread(title: str) -> Step:
    """Open the thread called ``title``, as enter on its line does."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        episode = next(
            (e for e, n in app.state.names.items() if n.title == title),
            None,
        ) or next(e for e, t in app.state.message_threads.items() if t.title == title)
        app.go_to_thread(episode)
        await pilot.pause()

    return step


def opening_board() -> Step:
    """``ctrl+x b``, then wait for the board's rows, as a person waits to see
    them before moving through them: the board is read as it opens."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until

        await pilot.press("ctrl+x", "b")
        await until(pilot, lambda: app.state.board is not None and bool(app.window.peek.stops))
        await pilot.pause()

    return step


def opening_stream() -> Step:
    """``ctrl+x s`` once the room is read, then wait for the stream's rows."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until

        await until(pilot, lambda: app.ready)
        await pilot.press("ctrl+x", "s")
        await until(
            pilot, lambda: bool(app.window.peek.stops) and app.window.peek.cursor is not None
        )
        await pilot.pause()

    return step


def opening_list(key: str) -> Step:
    """``ctrl+x`` and ``key``, then wait for the list to be read."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until

        await pilot.press("ctrl+x", key)
        await until(pilot, lambda: bool(app.window.peek.stops))
        await pilot.pause()

    return step


def opening_agents() -> Step:
    """``ctrl+x a``, then wait for who's here to be read."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until

        await pilot.press("ctrl+x", "a")
        await until(pilot, lambda: app.state.roster is not None and bool(app.window.peek.stops))
        await pilot.pause()

    return step


def opening_page(key: str) -> Step:
    """A memory's page in the peek, as choosing it in the picker opens it."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until

        app.read_page(key)
        await until(pilot, lambda: MemoryKey(key) in app.state.pages)
        await pilot.pause()

    return step


def picking(placeholder: str | None = None) -> Step:
    """Until a picker is up (the one saying ``placeholder``): it opens once its
    list is read, and keys pressed before then would go to the draft."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until
        from mycelium.tui.ui.screens.pick import PickScreen

        def up() -> bool:
            screen = app.screen
            return isinstance(screen, PickScreen) and placeholder in (None, screen.placeholder)

        await until(pilot, up)
        await pilot.pause()

    return step


def searched(query: str) -> Step:
    """Until the search or find in front has drawn the hub's answer to ``query``."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until
        from mycelium.tui.ui.screens.query import QueryScreen

        def answered() -> bool:
            screen = app.screen
            return isinstance(screen, QueryScreen) and screen.answered_for == query

        await until(pilot, answered)
        await pilot.pause()

    return step


def waiting_for_page(key: str) -> Step:
    """Until ``key``'s page is read."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.shots.camera import until

        await until(pilot, lambda: MemoryKey(key) in app.state.pages)
        await pilot.pause()

    return step


def heard(sender: str, text: str) -> Step:
    """``sender`` says ``text`` in the chat, now."""

    async def step(app: MyceliumApp, pilot: Pilot) -> None:
        from mycelium.tui.state import events as ev
        from mycelium.tui.state.model import Handle, MessageId, Said

        app.dispatch(ev.Arrived(Said(MessageId("heard"), Handle(sender), app.clock(), text)))
        await settling(app, pilot)

    return step


#: One message naming every kind of link the recording's room can show (its
#: threads' ids are shorter than a hub's, so none is one), and words with
#: slashes that are none.
LINKS = (
    "Notes are in decisions/release-cooldown, same as `reviews/lockfile-pin`. "
    "@reviewer the pin is in build/package.json (run /deploy after), "
    "logs at https://ci.example.com/run/7 for tracker:2290. "
    "Mail ops@example.com if the and/or case on v4.1.2 breaks."
)

DRAFT_4 = """@updater two things before the rotation:
- keep the nightly export on its old tokens until 22:00
- page me if a build calls an unknown host
Thanks!"""

DRAFT_LONG = "Here's the install log from last night:\n" + "\n".join(
    f"02:{i:02d}  install {2290 + i} ok  strcase-utils 4.1.2  {12 + i % 7}s" for i in range(40)
)

SCENES: tuple[Scene, ...] = (
    Scene("room"),
    Scene("room-light", dark=False),
    Scene("room-narrow", size=(80, 24)),
    Scene("open-all", steps=(keys("ctrl+o"),)),
    Scene("thread", steps=(opening_thread("Rotate the CI tokens the nightly build had"),)),
    Scene("message-thread", steps=(opening_thread("Which hosts may a build call?"),)),
    Scene("cursor", steps=(keys("up", "up"),)),
    # Enter on a message: its links, the second lit in the message, then its actions.
    Scene("message-menu", steps=(message_menu("the bad installs look like", "down"),)),
    Scene("message-links", steps=(heard("updater", LINKS),)),
    Scene("message-links-menu", steps=(heard("updater", LINKS), message_menu("Notes are in"))),
    Scene("status-menu", steps=(status_menu("Take strcase-utils"),)),
    # A new memory and a file added, each with a line; a member leaving, off
    # by default, has none.
    Scene("chat-events", steps=(heard_live(*CHAT_EVENTS),)),
    Scene("composer-4-lines", steps=(typing(DRAFT_4),)),
    Scene("composer-capped", steps=(pasting(DRAFT_LONG),)),
    Scene("mention-list", steps=(keys(*"thanks @b"),)),
    Scene("memory-link-list", steps=(keys(*"see [[strcase"),)),
    # The rest of the lit offer, faint after the cursor: a member, a memory, a
    # command, and one long enough to wrap onto the next row as typing would.
    Scene("composer-ghost-mention", steps=(keys(*"thanks @"),)),
    Scene("composer-ghost-mention-light", dark=False, steps=(keys(*"thanks @"),)),
    Scene("composer-ghost-memory", steps=(keys(*"see [[dec"),)),
    Scene("composer-ghost-memory-light", dark=False, steps=(keys(*"see [[dec"),)),
    Scene("composer-ghost-command", steps=(keys(*"/en"),)),
    Scene("composer-ghost-command-light", dark=False, steps=(keys(*"/en"),)),
    Scene(
        "composer-ghost-wraps",
        size=(60, 24),
        steps=(keys(*"the version question is settled, written up in [[dec"),),
    ),
    # A command's signature over the draft, and its argument's values.
    Scene("command-signature", steps=(keys(*"/engine "),)),
    Scene(
        "command-asks", steps=(sending_command("/schedule @updater daily 09:00 look at the board"),)
    ),
    Scene("keys", steps=(keys("question_mark"),)),
    # Who's working, over the composer: one in the chat, one in a task's thread.
    Scene(
        "working",
        steps=(
            working(("updater", None), ("reviewer", "Rotate the CI tokens the nightly build had")),
        ),
    ),
    # The opening, the band halfway across the "m", and the logo settled.
    Scene("opening", opening=6),
    Scene("opening-settled", opening=12),
    Scene("rooms", steps=(keys("ctrl+r"), keys(*"sc"))),
    Scene("empty-room", room=ROOMS[1]),
    Scene("board", steps=(opening_board(),)),
    Scene("board-light", dark=False, steps=(opening_board(),)),
    Scene("board-open-row", steps=(opening_board(), keys(*["down"] * 5, "enter"))),
    Scene("stream", steps=(opening_stream(),)),
    Scene("stream-light", dark=False, steps=(opening_stream(),)),
    # The room under load: threads running side by side, each in its lane.
    Scene("stream-busy", room=ROOMS[2], size=(140, 40), steps=(opening_stream(),)),
    # Enter on a thread's line opens the thread, with the stream still beside it.
    Scene("stream-to-thread", steps=(opening_stream(), keys("up", "up", "enter"))),
    Scene("schedules", steps=(opening_list("c"),)),
    Scene("schedules-light", dark=False, steps=(opening_list("c"),)),
    # Enter on a schedule: the app's row menu.
    Scene("schedule-chosen", steps=(opening_list("c"), keys("enter"), picking("lease-check"))),
    Scene("links", steps=(opening_list("l"),)),
    # Enter on a link: open it, copy it, or show where it was said.
    # A reference with an entry in the person's [links] opens too.
    Scene(
        "reference-chosen",
        steps=(opening_list("l"), keys(*["down"] * 4, "enter"), picking("tracker:1229")),
    ),
    Scene("link-chosen", steps=(opening_list("l"), keys("enter"), picking())),
    Scene("agents", steps=(opening_agents(),)),
    Scene("agents-light", dark=False, steps=(opening_agents(),)),
    Scene("agents-busy", room=ROOMS[2], size=(140, 40), steps=(opening_agents(),)),
    # Enter on an agent: what can be done with it.
    Scene("agents-chosen", steps=(opening_agents(), keys("enter"), picking("@updater"))),
    # What can be done to @reviewer, which has no owner on record.
    Scene("agents-acts", steps=(opening_agents(), keys("down", "enter"), picking("@reviewer"))),
    # Unregistering asks first, and says what happens.
    Scene(
        "agents-unregister",
        steps=(
            opening_agents(),
            keys("down", "enter"),
            picking("@reviewer"),
            keys(*"unregister", "enter"),
        ),
    ),
    # One of the person's machines runs @updater, so it can be stopped there too.
    Scene(
        "agents-unregister-stop",
        steps=(
            opening_agents(),
            keys("enter"),
            picking("@updater"),
            keys(*"unregister", "enter"),
        ),
    ),
    # Its terminal, read on this machine (a stand-in here, shots/panes.py).
    Scene(
        "agents-terminal",
        steps=(opening_agents(), keys("enter"), picking("@updater"), keys(*"watch", "enter")),
    ),
    Scene("memory-picker", steps=(keys("ctrl+x", "m"), picking(), keys(*"strcase"))),
    Scene("palette", steps=(keys("ctrl+p"), picking())),
    Scene("palette-light", dark=False, steps=(keys("ctrl+p"), picking())),
    Scene("palette-narrowed", steps=(keys("ctrl+p"), picking(), keys(*"open"))),
    # Chosen from the palette: the threads picker, read and open.
    Scene(
        "palette-to-threads",
        steps=(keys("ctrl+p"), picking(), keys(*"task", "enter"), picking("Open a task's thread")),
    ),
    Scene("threads-picker", steps=(keys("ctrl+x", "t"), picking())),
    Scene("files-picker", steps=(keys("ctrl+x", "f"), picking())),
    Scene("people-picker", steps=(keys("ctrl+x", "at"), picking())),
    Scene("search", steps=(keys("ctrl+f"), searched(""))),
    Scene("search-typed", steps=(keys("ctrl+f", *"strcase"), searched("strcase"))),
    Scene("find", steps=(keys("ctrl+x", "slash"), searched(""))),
    Scene("find-typed", steps=(keys("ctrl+x", "slash", *"strcase"), searched("strcase"))),
    Scene(
        "find-in-thread",
        steps=(
            opening_thread("Rotate the CI tokens the nightly build had"),
            keys("ctrl+x", "slash", *"dry run"),
            searched("dry run"),
        ),
    ),
    Scene("search-light", dark=False, steps=(keys("ctrl+f", *"strcase"), searched("strcase"))),
    # The hub reads the scope out of the query, and the chips say what it read.
    Scene(
        "search-scoped", steps=(keys("ctrl+f", *"memory: @updater"), searched("memory: @updater"))
    ),
    # Chosen: a memory's page opens beside the chat.
    Scene(
        "search-to-page",
        steps=(
            keys("ctrl+f", *"memory: rotation plan"),
            searched("memory: rotation plan"),
            keys("enter"),
            waiting_for_page("uploads/token-rotation-plan.markdown"),
        ),
    ),
    Scene("memory-page", steps=(opening_page(PAGE),)),
    Scene("memory-page-light", dark=False, steps=(opening_page(PAGE),)),
    # A review's frozen blocks, drawn in place of their fences.
    Scene("memory-blocks", steps=(opening_page(REVIEW),)),
    Scene("memory-blocks-light", dark=False, steps=(opening_page(REVIEW),)),
    Scene("memory-blocks-failed", steps=(opening_page(FAILED_REVIEW),)),
    Scene("memory-blocks-failed-light", dark=False, steps=(opening_page(FAILED_REVIEW),)),
    Scene("memory-blocks-git", steps=(opening_page(GIT_REVIEW),)),
    Scene("memory-blocks-git-light", dark=False, steps=(opening_page(GIT_REVIEW),)),
    # Enter on the diff, then "Unfold the diff": every line, by its number.
    Scene(
        "memory-blocks-diff-unfolded",
        steps=(opening_page(GIT_REVIEW), keys("down", "enter"), picking(), keys("enter")),
    ),
    # The diff's menu, then Details: what isn't drawn on the block.
    Scene(
        "memory-blocks-details",
        steps=(
            opening_page(GIT_REVIEW),
            keys("down", "enter"),
            picking(),
            keys("down", "down", "enter"),
            picking(),
        ),
    ),
    Scene("memory-blocks-checks", steps=(opening_page(CHECKS_REVIEW),)),
    Scene("memory-blocks-checks-light", dark=False, steps=(opening_page(CHECKS_REVIEW),)),
    # Enter on the first check: its menu offers to tick it.
    Scene(
        "memory-blocks-check-menu",
        steps=(opening_page(CHECKS_REVIEW), keys("enter"), picking()),
    ),
    # Enter on its first link: that page, with esc back to this one.
    Scene(
        "memory-followed",
        steps=(opening_page(PAGE), keys("enter"), waiting_for_page("context/goal")),
    ),
)
