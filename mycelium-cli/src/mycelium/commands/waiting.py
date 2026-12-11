# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
``mycelium waiting``: what is waiting on you in a room.

The same hub read the app's "Waiting on you" draws
(``GET /rooms/{room}/waiting?for=<handle>``): a message that asks you where you
haven't posted since, a flow step whose turn is yours, and an open task you
hold that waits on nothing. For an agent it's what's waiting on it.
"""

from __future__ import annotations

import json
import sys

import httpx
import typer
from rich.text import Text

from mycelium.board.epics import waiting_line
from mycelium.cli_options import acts_as, emits_json, in_room
from mycelium.client import typed_client
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref
from mycelium.terminal import Console

console = Console()


@doc_ref(
    usage="mycelium waiting [--as <handle>]",
    desc="What is waiting on you: asks you haven't answered, your turn in a flow, and your open tasks.",
    group="board",
)
@in_room()
@acts_as()
@emits_json()
def waiting(ctx: typer.Context, room: str, handle: str) -> None:
    """Show what is waiting on you in the room."""
    from mycelium.board.tasks import waiting_on
    from mycelium.exceptions import HubError

    cfg = MyceliumConfig.load()
    try:
        with typed_client(cfg, timeout=30, raise_on_unexpected_status=False) as client:
            read = waiting_on(client, room, handle)
    except httpx.HTTPError as e:
        console.print(f"[red]✗[/red] hub unreachable: {e}")
        raise typer.Exit(1) from e
    except HubError as e:
        said = e.content.decode(errors="replace")
        console.print(f"[red]✗[/red] HTTP {e.status_code}: {said[:200]}")
        raise typer.Exit(1) from None
    if ctx.obj and ctx.obj.get("json"):
        sys.stdout.write(json.dumps(read.to_dict(), indent=2) + "\n")
        return
    if not read.items:
        console.print(f"Nothing is waiting on @{read.handle} in {room}.")
        return
    heading = Text()
    heading.append(f"Waiting on @{read.handle} in {room}", style="bold")
    heading.append(f"  {len(read.items)}", style="dim")
    console.print(heading)
    for item in read.items:
        console.print(waiting_line(item))
        # A question or a turn wants a reply; a task that's yours wants opening;
        # an agent's ask is answered on its card.
        if item.kind == "approve":
            how = "Answer it on its card in the app."
        elif item.kind == "task" and item.key:
            how = f"Open: mycelium board messages {item.key} --room {room}"
        else:
            task = f" --task {item.key}" if item.key else ""
            how = f'Reply: mycelium respond --room {room}{task} --body "…"'
        console.print(Text(f"    {how}", style="dim"))
