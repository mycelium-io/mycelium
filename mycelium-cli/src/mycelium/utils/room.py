# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Room utilities for Mycelium CLI."""

from mycelium import terminal
from mycelium.config import MyceliumConfig
from mycelium.exceptions import MyceliumError


def ensure_room_set(
    config: MyceliumConfig,
    room_override: str | None = None,
) -> str:
    active_room = config.get_active_room()

    if room_override is not None:
        if room_override.strip() == "":
            raise MyceliumError(
                "Empty room name not allowed",
                suggestion="Run 'mycelium room use <room-name>' to set your active room",
            )
        target_room = room_override
    elif active_room:
        target_room = active_room
    else:
        raise MyceliumError(
            "No room set",
            suggestion="Run 'mycelium room use <room-name>' first",
        )

    if target_room != active_room:
        if active_room:
            terminal.secho(f"Switching room: {active_room} → {target_room}", dim=True)
        else:
            terminal.secho(f"Setting room: {target_room}", dim=True)
        config.init_project(room_name=target_room)
        config.save()

    return target_room
