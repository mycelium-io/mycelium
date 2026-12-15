# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""An agent's terminal, read on this machine for the TUI's window, and sent
nowhere.

**An agent's screen never goes to the hub.** It can show a key, a token or
private code, so it's read here, drawn here, and kept nowhere else: this module
imports nothing that talks to a hub, :class:`~.session.Session` never sees a
screen, and ``tests/tui/test_panes.py`` holds both.

The pane is found the way the desktop app finds it (``terminal.rs``): in the
herdr registry Mycelium keeps of its own agents (``~/.mycelium/herdr``), by
room and handle. Nothing here takes a pane id, so it can't read the person's
own shells or any other terminal.
"""

from __future__ import annotations

from dataclasses import dataclass

from mycelium.integrations.herdr.bridge import HerdrBridge
from mycelium.tui.data import clean

#: How much of a terminal is read: its screen and some lines above it.
SCREEN_LINES = 200

NOT_HERE = "That agent isn't running in a terminal on this machine."
UNREAD = "herdr couldn't read that terminal. It may have closed."


@dataclass(frozen=True)
class Screen:
    """What an agent's terminal shows, or why it can't be shown."""

    text: str | None
    why: str | None = None


def here(room: str, handle: str, *, bridge: HerdrBridge | None = None) -> bool:
    """Whether the agent has a terminal on this machine to watch."""
    if not _named(room, handle):
        return False
    return (bridge or HerdrBridge()).registry.get(room, handle) is not None


def screen(room: str, handle: str, *, bridge: HerdrBridge | None = None) -> Screen:
    """The agent's terminal now, with the control characters a screen holds
    taken out before it's drawn (:mod:`.clean`)."""
    bridge = bridge or HerdrBridge()
    pane = bridge.registry.get(room, handle) if _named(room, handle) else None
    if pane is None:
        return Screen(None, NOT_HERE)
    text = bridge.read_pane(pane.pane, lines=SCREEN_LINES)
    if text is None:
        return Screen(None, UNREAD)
    return Screen(clean.scrub(text))


def _named(room: str, handle: str) -> bool:
    """A room and a handle, never a path into the registry's keys."""
    return bool(room) and bool(handle) and "/" not in room and "/" not in handle


class Local:
    """The terminals of the agents on this machine, for the app to watch. The
    app is handed one, so a test or a shot can hand it a stand-in."""

    def __init__(self, bridge: HerdrBridge | None = None) -> None:
        self.bridge = bridge

    def here(self, room: str, handle: str) -> bool:
        return here(room, handle, bridge=self.bridge)

    def screen(self, room: str, handle: str) -> Screen:
        return screen(room, handle, bridge=self.bridge)
