# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium tui``: a room's chat, full screen in the terminal."""

from __future__ import annotations

import sys

import typer

from mycelium.cli_options import acts_as, in_room
from mycelium.doc_ref import doc_ref

INSTALL_HINT = (
    "The TUI needs Textual, which the CLI leaves out to stay small. Add it with:\n"
    "  uv tool install --force 'mycelium-cli[tui]'\n"
    "or, in a checkout: uv sync --extra tui"
)


@doc_ref(
    usage="mycelium tui [--room <room>] [--as <handle>] [--light]",
    desc="Open a room's chat full screen in the terminal: threads, markdown and a composer.",
    group="room",
)
@in_room()
@acts_as(optional=True)
def tui(
    room: str,
    handle: str | None,
    light: bool = typer.Option(
        False, "--light", help="Start in the light theme (ctrl+t switches)."
    ),  # noqa: FBT001
) -> None:
    """Open the room's chat full screen. `?` lists the keys."""
    from mycelium import tui as package

    if not package.available():
        typer.echo(INSTALL_HINT, err=True)
        raise typer.Exit(1)
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        typer.echo(
            "The TUI needs a terminal. To follow a room in a pipe, use: mycelium room watch",
            err=True,
        )
        raise typer.Exit(2)

    from mycelium import caller
    from mycelium.client import hub_client, typed_client
    from mycelium.config import MyceliumConfig
    from mycelium.tui.app import MyceliumApp
    from mycelium.tui.data.session import Session
    from mycelium.tui.state.model import Handle, RoomName

    config = MyceliumConfig.load()
    # Who writes: the person running it, by the one rule (``caller.handle``).
    # With nobody to write as, the chat is read-only and says so.
    acting = caller.handle(config, handle).value
    with typed_client(config, handle=acting) as client:
        MyceliumApp(
            Session(client, Handle(acting) if acting else None),
            RoomName(room),
            dark=not light,
            connect=lambda: hub_client(config, timeout=None, handle=acting),
        ).run()
