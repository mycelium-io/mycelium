# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium tui``: a room's chat, full screen in the terminal."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

import typer

from mycelium import terminal
from mycelium.cli_options import acts_as, in_room
from mycelium.doc_ref import doc_ref

if TYPE_CHECKING:
    from mycelium.tui.data.session import Session
    from mycelium.tui.state.model import RoomName


@doc_ref(
    usage="mycelium tui [--room <room>] [--as <handle>] [--light]",
    desc=(
        "Open a room's chat full screen in the terminal: threads, markdown and a composer. "
        "A bare `mycelium` in your own terminal opens it too."
    ),
    group="room",
)
@in_room(
    resolve=False,
    help="Room to open. Without one, this terminal's room, else pick one from the hub's rooms.",
)
@acts_as(optional=True)
def tui(
    room: str | None,
    handle: str | None,
    light: bool = typer.Option(
        False, "--light", help="Start in the light theme (ctrl+t switches)."
    ),  # noqa: FBT001
) -> None:
    """Open the room's chat full screen. `?` lists the keys.

    A bare `mycelium` in your own terminal opens it too; piped, scripted or
    in an agent's pane, a bare `mycelium` prints this help instead.
    """
    if not in_a_terminal():
        terminal.echo(
            "The TUI needs a terminal. To follow a room in a pipe, use: mycelium room watch",
            err=True,
        )
        raise typer.Exit(2)
    _open(room, handle, light=light)


def in_a_terminal() -> bool:
    """Whether a person is at this end: both stdin and stdout are a terminal."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def opens_bare() -> bool:
    """Whether a bare ``mycelium`` opens the TUI: in a person's terminal, and
    never for an agent, even one with a terminal of its own. An agent is a
    pane the runner or herdr marks, or anything acting as a handle through
    ``MYCELIUM_AGENT_HANDLE``: a harness outside herdr can run its commands in
    a pseudo-terminal and mark nothing else. A person who sets that in their
    own shell gets the help, and ``mycelium tui`` still opens it for them."""
    import os

    from mycelium import caller

    if os.environ.get(caller.HANDLE_ENV, "").strip():
        return False
    return in_a_terminal() and not caller.in_agent_pane()


def open_bare() -> None:
    """A bare ``mycelium`` in a person's terminal: the room it's in. Run
    outside Typer's app, so its exit is said as a plain exit status."""
    try:
        _open(None, None, light=False)
    except typer.Exit as done:
        raise SystemExit(done.exit_code) from None


def _open(room: str | None, handle: str | None, *, light: bool) -> None:
    from mycelium import caller
    from mycelium.client import hub_client, typed_client
    from mycelium.config import MyceliumConfig
    from mycelium.tui.app import MyceliumApp
    from mycelium.tui.data import ready
    from mycelium.tui.data.session import Session
    from mycelium.tui.state.model import Handle, RoomName
    from mycelium.tui.state.sweep import Opening

    config = MyceliumConfig.load()
    said = ready.check(config, room)
    if isinstance(said, ready.NotReady):
        terminal.echo(said.said, err=True)
        raise typer.Exit(1)
    # Who writes: the person running it, by the one rule (``caller.handle``).
    # With nobody to write as, the chat is read-only and says so.
    acting = caller.handle(config, handle).value
    with typed_client(config, handle=acting) as client:
        session = Session(client, Handle(acting) if acting else None)
        chosen = (
            RoomName(said.room)
            if isinstance(said, ready.Ready)
            else _first_room(session, light=light)
        )
        if chosen is None:
            return
        MyceliumApp(
            session,
            chosen,
            dark=not light,
            connect=lambda: hub_client(config, timeout=None, handle=acting),
            opening=Opening(),
        ).run()


def _first_room(session: Session, *, light: bool) -> RoomName | None:
    """No room was chosen and this terminal isn't in one: pick one on the
    room switcher. None when nothing's picked. With no rooms to pick from,
    or none listed, it says what to run instead, as before."""
    from mycelium.tui.data import ready
    from mycelium.tui.first_room import FirstRoom
    from mycelium.tui.state import events as ev

    listed = session.rooms()
    if isinstance(listed, ev.Problem):
        terminal.echo(f"{listed.reason}\n{ready.PICK_A_ROOM}", err=True)
        raise typer.Exit(1)
    if not listed:
        terminal.echo(ready.PICK_A_ROOM, err=True)
        raise typer.Exit(1)
    return FirstRoom(listed, dark=not light).run()
