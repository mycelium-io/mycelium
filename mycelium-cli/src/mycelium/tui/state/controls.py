# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What can be done to a member from the agents peek, and what each says
before it's done: the app's Members rail (``agents-panel.tsx``) as rules.

Pause, resume and stop are the owner's alone; the hub refuses anyone else.
An agent with no owner on record can be paused and resumed by anyone, but
stopped by no one, since a stop closes a pane on someone's machine. An engine
is run by the hub and can only be unregistered. Stop, unregister and taking a person
out are each asked about first (:class:`Asking`), with what happens said.
"""

from __future__ import annotations

from enum import Enum

from mycelium.tui.state.agents import Agent, Machine, Roster, same
from mycelium.tui.state.asking import Asking
from mycelium.tui.state.model import Handle, RoomName


class Act(Enum):
    PAUSE = "pause"
    RESUME = "resume"
    STOP = "stop"
    UNREGISTER = "unregister"
    REMOVE = "remove"


#: Each act as a choice in the member's menu: its label and a quieter word.
LABELS = {
    Act.PAUSE: ("Pause", "nothing wakes it until it's resumed"),
    Act.RESUME: ("Resume", "it can be woken again"),
    Act.STOP: ("Stop…", "asks first"),
    Act.UNREGISTER: ("Unregister…", "asks first"),
    Act.REMOVE: ("Remove from the room…", "asks first"),
}


def acts(handle: Handle, roster: Roster, me: Handle | None) -> tuple[Act, ...]:
    """What ``me`` can do to ``handle`` here, in the menu's order."""
    agent = next((a for a in roster.agents if a.handle == handle), None)
    if agent is None:
        is_person = any(p.handle == handle for p in roster.people)
        return (Act.REMOVE,) if is_person else ()
    if agent.engine:
        return (Act.UNREGISTER,)
    return (*_controls(agent, roster, me), Act.UNREGISTER)


def _controls(agent: Agent, roster: Roster, me: Handle | None) -> tuple[Act, ...]:
    if me is None or (agent.owner is not None and not same(agent.owner, me)):
        return ()
    pause = Act.RESUME if agent.handle in roster.paused else Act.PAUSE
    return (pause, Act.STOP) if same(agent.owner, me) else (pause,)


def asking(
    act: Act, handle: Handle, room: RoomName, machine: Machine | None = None
) -> Asking | None:
    """The question asked before ``act``; None for one done when chosen. An
    agent one of the person's machines runs can be stopped there too when
    it's unregistered: a session left running would go on acting as a handle
    the room no longer lists."""
    if act is Act.STOP:
        return Asking(
            f"Stop @{handle}?",
            f"Stop @{handle} to free its memory? Its pane stays, so it can be started again.",
            "Stop",
        )
    if act is Act.UNREGISTER:
        return Asking(
            f"Unregister @{handle}?",
            f"This removes @{handle} from {room}. Its notes and logs stay, so it can be registered again.",
            "Unregister",
            also=f"Also stop it on {machine.name}" if machine is not None else None,
        )
    if act is Act.REMOVE:
        return Asking(
            f"Remove @{handle} from {room}?",
            f"@{handle} is taken off {room}'s members. In a room anyone can post in, "
            "they rejoin if they post here.",
            "Remove",
        )
    return None
