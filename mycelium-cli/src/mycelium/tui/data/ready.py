# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Whether the TUI has a room to open, or what to run first.

Asked before the window opens, so a machine with no hub, a hub that won't take
this terminal's credential, or no room to open gets a plain line that says
what to run, never a full-screen app with nothing in it. It asks only what
the CLI's own checks ask (:mod:`mycelium.hub_check`, :mod:`mycelium.caller`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from mycelium import caller, hub_check
from mycelium.tui.data import clean

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig


@dataclass(frozen=True)
class Ready:
    room: str


@dataclass(frozen=True)
class NoRoom:
    """The hub answers, but no room was chosen and this terminal isn't in
    one: the TUI opens on the room switcher (:mod:`..first_room`)."""


#: What's said when there's no room to open and none to pick from.
PICK_A_ROOM = (
    "Pick a room to open first:\n"
    "  mycelium ls               lists the rooms\n"
    "  mycelium room use <name>  makes one this terminal's room\n"
    "or open one by name: mycelium tui --room <name>"
)


@dataclass(frozen=True)
class NotReady:
    #: What's missing and what to run, as plain lines for the terminal.
    said: str


def check(config: MyceliumConfig, room: str | None = None) -> Ready | NoRoom | NotReady:
    """``Ready`` with the room to open, or what to run first, with no control
    character from the hub in it (:mod:`.clean`)."""
    return clean.scrub(_check(config, room))


def _check(config: MyceliumConfig, room: str | None = None) -> Ready | NoRoom | NotReady:
    """``Ready`` with the room to open, or what to run first. ``room`` is one
    already chosen (``--room``); without one, it's the room this terminal is in."""
    url = config.server.api_url
    health = hub_check.health(url)
    if not health.answered:
        return NotReady(
            f"No hub answers at {url}.\n"
            "  To run one on this computer:  mycelium install\n"
            "  If it's installed but stopped: mycelium up\n"
            "  To use another hub:           mycelium config set server.api_url <url>"
        )
    credential = hub_check.credential(config)
    if credential is not None and not credential.accepted:
        return NotReady(
            f"The hub at {url} needs you signed in: {credential.problem()}.\n  {credential.fix}"
        )
    chosen = room or caller.room(config, None).value
    if not chosen:
        return NoRoom()
    return Ready(chosen)
