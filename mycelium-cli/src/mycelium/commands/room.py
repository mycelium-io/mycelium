# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Room management commands for Mycelium CLI.

Commands:
- (default): Show current active room
- ls: List rooms
- create: Create a new room
- use: Switch active room context
- delete: Delete a room
- watch: Stream a room's messages live
- send: Broadcast a chat message into a room (an @handle mention summons a
  registered engine, e.g. @synthesizer)
- messages: Show a room's recent messages
- export: Write a room's whole history to local JSON lines
- delegate: Delegate a task to an agent in a room
- clone: Clone a room from a remote backend instance
"""

import json as json_module
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import typer
from rich.markup import escape

from mycelium import chat, rooms, terminal
from mycelium import memory as room_memory
from mycelium.cli_options import acts_as, confirms, emits_json, in_room, paged
from mycelium.client import hub_client, hub_error_detail
from mycelium.client import typed_client as _typed_client
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref
from mycelium.error_handler import print_error
from mycelium.exceptions import MyceliumError
from mycelium.identity import resolve_actor
from mycelium.message_format import envelope_of, frame_kind, is_room_episode
from mycelium.names import who
from mycelium.text_input import takes_text
from mycelium_backend_client.errors import UnexpectedStatus

if TYPE_CHECKING:
    from mycelium.live_view import LiveView
    from mycelium_backend_client.models import RoomMembers, RoomPresenceRead

app = typer.Typer(
    help="Shared spaces for agent coordination. Rooms are persistent namespaces for memory and coordination. Spawn sessions within rooms for real-time negotiation.",
    invoke_without_command=True,
)


@app.callback(invoke_without_command=True)
def room_main(ctx: typer.Context) -> None:
    """Show current active room or manage rooms."""
    if ctx.invoked_subcommand is not None:
        return

    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()
        active_room = config.get_active_room()

        if not active_room:
            if json_output:
                terminal.echo(json_module.dumps({"active_room": None}))
            else:
                terminal.secho("No active room set.", fg=typer.colors.YELLOW)
                terminal.echo("Set a room with: mycelium room use <name>")
            raise typer.Exit(1)

        with _typed_client(config) as client:
            found = rooms.list_rooms(client, name=active_room, limit=1, viewer=_viewer(config))

        if not found:
            terminal.secho(f"Active room '{active_room}' not found on server.", fg=typer.colors.RED)
            raise typer.Exit(1)

        room = found[0]
        if json_output:
            terminal.echo(json_module.dumps(room.to_dict(), indent=2, default=str))
        else:
            terminal.secho(f"Current Room: {room.name}", fg=typer.colors.GREEN, bold=True)
            terminal.echo(f"  ID:      {room.id}")
            terminal.echo(f"  Created: {room.created_at.isoformat()[:10]}")

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


def _viewer(config: MyceliumConfig) -> str | None:
    """Who is listing, so the hub includes their private rooms."""
    return resolve_actor(config, require=False, fallback="") or None


@doc_ref(
    usage="mycelium room ls",
    desc="List the shared rooms and your private ones.",
    group="room",
)
@app.command("ls")
@paged()
@emits_json()
def list_rooms(
    ctx: typer.Context,
    limit: int = 1000,
    name: str | None = typer.Option(None, "--name", help="Only rooms with this name."),
) -> None:
    """List available rooms."""
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()

        with _typed_client(config) as client:
            found = rooms.list_rooms(client, name=name, limit=limit, viewer=_viewer(config))

        if json_output:
            terminal.echo(json_module.dumps([r.to_dict() for r in found], indent=2, default=str))
        else:
            if not found:
                terminal.echo("No rooms found.")
                terminal.echo("Create a room with: mycelium room create <name>")
                return

            active_room = config.get_active_room()
            terminal.secho(f"Rooms ({len(found)})", bold=True)
            terminal.echo("")

            for room in found:
                is_active = room.name == active_room
                created_at = room.created_at.isoformat()[:10]
                private = ", private" if room.is_public is False else ""
                if is_active:
                    terminal.secho(f"  * {room.name}", fg=typer.colors.GREEN, bold=True, nl=False)
                    terminal.echo(f"  (created {created_at}{private})")
                else:
                    terminal.echo(f"    {room.name}  (created {created_at}{private})")

            terminal.echo("")
            terminal.echo("Use 'mycelium room use <name>' to set the active room")

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room create <name> [--private]",
    desc=(
        "Create a new persistent coordination room. <code>--private</code> lists it only"
        " for you (and members you add); anyone who knows its name can still open it."
    ),
    group="room",
)
@app.command()
@acts_as("owner", optional=True)
@emits_json()
def create(
    ctx: typer.Context,
    name: str | None = typer.Argument(None, help="Room name"),
    public: bool = typer.Option(
        True,
        "--public/--private",
        help="Private rooms are listed only for you. It hides the room; it doesn't lock it.",
    ),
    owner: str | None = None,
) -> None:
    """Create a new room."""
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()

        if name is None:
            name = typer.prompt("Room name")

        with _typed_client(config) as client:
            # A private room is listed for its owner, so it needs one; the hub
            # says so plainly when nobody could be named.
            created = rooms.create_room(client, name, public=public, owner=owner)

        # The hub owns the room dir + store; a spoke keeps no local copy. Any
        # local dir an agent needs (e.g. agents/ for a manifest) is created
        # lazily on write, so nothing to pre-create here.
        if json_output:
            terminal.echo(json_module.dumps(created.to_dict(), indent=2, default=str))
        else:
            terminal.secho(
                f"Created room: {created.name}",
                fg=typer.colors.GREEN,
            )
            terminal.echo(f"  ID:      {created.id}")
            terminal.echo(f"  Created: {created.created_at.isoformat()[:10]}")
            terminal.echo("")
            terminal.echo(f"  Run 'mycelium room use {name}' to make it your active room")

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room use <name>",
    desc="Switch active room. Subsequent <code>memory</code> and <code>message</code> commands use this room by default.",
    group="room",
)
@app.command("use")
@emits_json()
def use(
    ctx: typer.Context,
    room_name: str = typer.Argument(..., help="Room name to set as active"),
) -> None:
    """Switch active room for this project."""
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()

        with _typed_client(config) as client:
            if not rooms.list_rooms(client, name=room_name, limit=1):
                raise MyceliumError(
                    f"Room '{room_name}' not found",
                    suggestion=f"Create it first with: mycelium room create {room_name}",
                )

        config.init_project(room_name=room_name)
        config.save()

        if json_output:
            terminal.echo(json_module.dumps({"room": room_name}))
        else:
            terminal.secho(f"Room set: {room_name}", fg=typer.colors.GREEN)
            terminal.echo(
                "Next: see what needs doing with 'mycelium board', "
                "and take a task with 'mycelium board claim <id>'"
            )

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room delete <name> [<name> ...] [--yes]",
    desc="Delete one or more rooms and all their data (memories, sessions, messages).",
    group="room",
)
@app.command()
@confirms("force", also_force=True)
def delete(
    ctx: typer.Context,
    room_names: list[str] = typer.Argument(..., help="Room name(s) to delete"),
    force: bool = False,
) -> None:
    """Delete one or more rooms."""
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        config = MyceliumConfig.load()

        if not force:
            if len(room_names) == 1:
                prompt = f"Delete room '{room_names[0]}'? This cannot be undone."
            else:
                names_list = ", ".join(f"'{n}'" for n in room_names)
                prompt = f"Delete {len(room_names)} rooms ({names_list})? This cannot be undone."
            if not typer.confirm(prompt):
                terminal.echo("Canceled.")
                raise typer.Exit(0)

        for room_name in room_names:
            with _typed_client(config) as client:
                rooms.delete_room(client, room_name)

            terminal.secho(f"Room '{room_name}' deleted.", fg=typer.colors.GREEN)

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room clone <room-name> [--from <api-url>]",
    desc="Clone a room from a remote backend: fetches all memories via HTTP and writes them locally.",
    group="room",
)
@app.command("clone")
def clone_room(
    ctx: typer.Context,
    room_name: str = typer.Argument(..., help="Room name to clone"),
    from_url: str | None = typer.Option(
        None, "--from", help="Backend API URL (defaults to configured api_url)"
    ),
) -> None:
    """Clone a room from a remote backend instance via HTTP.

    Fetches all memories from the remote backend and writes them to the local
    .mycelium/rooms/ directory. Sets the room as active.

    Examples:
        mycelium room clone mycelium-dev
        mycelium room clone mycelium-dev --from http://18.216.86.206:8000
    """
    from mycelium.filesystem import (
        ensure_room_structure,
        get_mycelium_dir,
        write_hub_memories,
    )

    try:
        config = MyceliumConfig.load()
        api_url = from_url or config.server.api_url

        rooms_dir = get_mycelium_dir() / "rooms"
        rooms_dir.mkdir(parents=True, exist_ok=True)
        target = rooms_dir / room_name

        if target.exists():
            terminal.secho(f"Room directory already exists: {target}", fg=typer.colors.RED)
            raise typer.Exit(1)

        terminal.echo(f"Cloning {room_name} from {api_url}...")

        try:
            with _typed_client(config, base_url=api_url, timeout=60) as client:
                memories = room_memory.list_memories(client, room_name, limit=1000)
        except UnexpectedStatus as e:
            raise MyceliumError(
                hub_error_detail(e.content) or f"the hub answered {e.status_code}"
            ) from None

        ensure_room_structure(target)

        written, skipped = write_hub_memories(target, memories)
        for why in skipped:
            terminal.echo(f"Skipped: {why}", err=True)

        terminal.secho(f"Cloned room: {room_name} ({written} memories)", fg=typer.colors.GREEN)

        config.rooms.active = room_name
        config.save()

        # Reindex local copy against the configured backend
        terminal.echo("Re-indexing...")
        try:
            with _typed_client(config, timeout=120) as client:
                stats = rooms.reindex(client, room_name)
            if stats is None:
                msg = "reindex refused"
                raise MyceliumError(msg)  # noqa: TRY301
            terminal.echo(f"  Indexed {stats.indexed} memories")
        except Exception:
            terminal.echo(
                "[dim]  Reindex skipped. Run 'mycelium memory reindex' when backend is available[/dim]"
            )

        terminal.echo(f"\nRoom '{room_name}' is now active.")

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


def _one_room(positional: str | None, flag: str | None) -> str | None:
    """The room a command was given, as its argument or as ``--room``.

    Both spellings are accepted because every other command takes ``--room``,
    and the prompts agents get are written that way. Two different rooms is a
    mistake, not a choice to make silently.
    """
    if positional and flag and positional != flag:
        raise typer.BadParameter(f"two rooms given: {positional} and --room {flag}")
    return positional or flag


def _resolve_room(config: MyceliumConfig, channel: str | None = None) -> str:
    """
    Resolve the coordination room name.

    The order is ``caller.room``'s: the --room flag, MYCELIUM_ROOM_ID, this
    folder's membership (``mycelium join``), then the active room ('mycelium
    room use'). With none of them it's an error.
    """
    from mycelium.cli_options import resolve_room

    return resolve_room(config, channel)


def _agent_owner_map(room_name: str) -> dict[str, str]:
    """Map each agent handle to its owner, for agents that declare one.

    Resolved from the room's manifests so attribution reflects current
    ownership, not a value stamped on the message.
    """
    try:
        from mycelium.agents import room_manifests

        return {m.handle: m.owner for m in room_manifests(room_name) if m.owner}
    except Exception:  # noqa: BLE001, attribution is best-effort, never fatal
        return {}


def frame_episode(mtype: str, msg: dict, data: dict) -> str | None:
    """The episode a tail frame belongs to, however it reached the tail.

    Chat arrives two ways — the history replay's folded row, which carries the
    episode as a plain field, and the live stream's raw message, which
    carries it in the header — so the question "which conversation is this?" has
    to be asked of both shapes to be worth asking at all.
    """
    if frame_kind(mtype) == "exchange":
        header = envelope_of(data).get("header") or {}
        episode = (header.get("message") or {}).get("episode")
    else:
        episode = msg.get("episode") or data.get("episode")
    return episode if isinstance(episode, str) and episode else None


def in_a_thread(room: str, mtype: str, msg: dict, data: dict) -> bool:
    """Whether this frame's prose belongs to a thread rather than to the room.

    The room's account of a thread is the **ping** — that a task moved, not what
    was said in it. So the prose itself does not also draw here: printing both
    would be the argument plus a line saying an argument happened, which is
    worse than either. It is not lost, it is placed; ``board messages`` reads it.

    A frame with no episode at all predates threading and is the room's.
    """
    episode = frame_episode(mtype, msg, data)
    return episode is not None and not is_room_episode(room, episode)


def _ping_line(data: dict, stamp: str) -> str | None:
    """Render a thread's activity as the one line it is meant to be.

    A ping says a task moved and deliberately not what was said in it — that is
    how the room stays readable while agents argue inside a row. So the tail
    gets the thread's short id, who wrote, and the way to read it, rather than
    an echo of the prose.

    One line per ping, not a coalesced counter: a tail is a tail, and rewriting
    a line that has already scrolled past is what this surface declines to do
    for an amendment too.
    """
    from mycelium.message_format import ping_of

    ping = ping_of(data)
    if ping is None:
        return None
    thread = str(ping.get("episode", "")).rsplit(":", 1)[-1] or "?"
    who = ping.get("sender")
    by = f" [dim]· @{who}[/]" if who else ""
    return (
        f"  {stamp}  [dim]·[/] activity in [cyan]{thread}[/]{by} [dim]· board messages {thread}[/]"
    )


def chat_line(mtype: str, msg: dict, data: dict, sender: str, stamp: str, own: str) -> str | None:
    """Render one chat message for the live tail, or None if it carries no prose.

    Chat reaches the tail two ways: the history replay hands back a plain
    ``broadcast`` the backend has already folded (so a revised message arrives as
    its newest text, stamped ``edited_at``), while the live stream carries the raw
    message — including an amendment, which arrives as the message it is. A
    tail is a tail: it shows the amendment as it lands rather than rewriting a line
    that already scrolled past, but marks it an edit and names what it revises.
    """
    if frame_kind(mtype) == "exchange":
        if ping := _ping_line(data, stamp):
            return ping
        content = data.get("content", "")
        if not content:
            return None  # presence/control payloads carry no prose
        header = envelope_of(data).get("header") or {}
        if header.get("subkind") == "amend":
            parents = header.get("message", {}).get("parents") or []
            revises = f" [dim]{parents[0][:8]}[/]" if parents else ""
            return f"  {stamp}  [yellow]{sender}[/]{own} [dim]✎ edits[/]{revises}: {content}"
        return f"  {stamp}  [yellow]{sender}[/]{own}: {content}"

    content = msg.get("content", "")
    color = "yellow" if mtype == "broadcast" else "blue"
    edited = " [dim](edited)[/]" if msg.get("edited_at") else ""
    return f"  {stamp}  [{color}]{sender}[/]{own}: {content}{edited}"


def _thread_view(config: MyceliumConfig, room_name: str) -> "LiveView":
    """The live view over the whole room: every thread's messages, each
    labeled with its task, and the board's notices. Each thread's task is
    known up front from the board, and kept current by the notices."""
    from mycelium.chat import thread_tasks
    from mycelium.live_view import LiveView

    view = LiveView()
    for episode, (key, title) in thread_tasks(config, room_name).items():
        view.titles[episode] = title
        view.keys[episode] = key
    return view


def _thread_line(view: "LiveView", msg: dict, data: dict) -> str | None:
    """A thread's message or a board notice, as ``view`` draws it. A message
    read back from history carries its text bare, where the stream carries the
    whole envelope, so it's handed over the way the stream would."""
    streamed = data is not msg and frame_kind(str(msg.get("message_type") or "")) == "exchange"
    frame = (
        msg
        if streamed
        else {
            **msg,
            "message_type": "envelope_exchange",
            "content": json_module.dumps({"content": str(msg.get("content") or "")}),
        }
    )
    return view.render(frame)


#: The hub's "is working" frame (``app.services.activity``): carried only on
#: the live stream, never saved in the room.
ACTIVITY_TYPE = "agent_activity"

#: How often, at most, the board is read again for a thread no task was known
#: for (one filed after the watch started).
TASKS_REFRESH_S = 60


class _ActivityTasks:
    """Which task an activity frame's thread belongs to, read from the board
    once and again (at most every ``TASKS_REFRESH_S``) for a thread it doesn't
    know yet."""

    def __init__(self, config: MyceliumConfig, room_name: str) -> None:
        self.config = config
        self.room_name = room_name
        self.tasks: dict[str, tuple[str, str]] = {}
        self.read_at: float | None = None

    def _read(self) -> None:
        import time

        from mycelium.chat import thread_tasks

        self.read_at = time.monotonic()
        try:
            self.tasks = thread_tasks(self.config, self.room_name)
        except Exception:  # noqa: BLE001 - a task's name is a nicety, never a failure
            pass

    def of(self, episode: object) -> dict[str, str] | None:
        """``{"key", "title"}`` of the task ``episode`` is the thread of, or None."""
        import time

        if not isinstance(episode, str) or not episode or is_room_episode(self.room_name, episode):
            return None
        if self.read_at is None or (
            episode not in self.tasks and time.monotonic() - self.read_at >= TASKS_REFRESH_S
        ):
            self._read()
        found = self.tasks.get(episode)
        return {"key": found[0], "title": found[1]} if found else None


def _activity_line(frame: dict, task: dict[str, str] | None, stamp: str) -> str | None:
    """One activity frame as the terminal says it: who is working, and where."""
    handle = escape(str(frame.get("handle") or frame.get("sender_handle") or "?"))
    if frame.get("state") == "responding":
        where = f" in [cyan]{escape(task['title'])}[/]" if task else ""
        return f"  {stamp}  [dim]·[/] [yellow]@{handle}[/] is working{where}"
    if frame.get("state") == "done":
        return f"  {stamp}  [dim]· @{handle} is done[/]"
    return None


#: The room setting that says what its chat shows, the kind in it for a
#: thread's messages, and the values that kind takes
#: (``contracts/chat-events.json``).
CHAT_EVENTS_SETTING = "chat-events"
THREAD_MESSAGES_KIND = "thread-message"
THREAD_MESSAGES_CHOICES = ("each", "latest", "off")
THREAD_MESSAGES_DEFAULT = "each"


def _room_chat_events(config: MyceliumConfig, room_name: str) -> dict[str, str]:
    """What the room's chat shows (its ``chat-events``): the kinds it set, or
    none when it can't be read, so every kind reads as its default."""
    from mycelium import chat_events
    from mycelium_backend_client.api.room_settings import (
        list_room_settings_api_rooms_room_name_settings_get as list_settings,
    )
    from mycelium_backend_client.models import RoomSettingRead

    try:
        with _typed_client(config, timeout=10, raise_on_unexpected_status=False) as client:
            found = list_settings.sync(room_name, client=client)
    except Exception:
        return {}
    for setting in found if isinstance(found, list) else []:
        if isinstance(setting, RoomSettingRead) and setting.id == CHAT_EVENTS_SETTING:
            return chat_events.room_choice(setting.value)
    return {}


class _ThreadPings:
    """Which of a room's pings the watch prints, as the ``thread-message``
    kind in its ``chat-events`` setting says: ``each`` a line per ping, ``off`` none, and ``latest`` one
    per run from a thread. A tail can't rewrite a line it has printed, so
    ``latest`` prints a run's first ping and leaves out the rest of it."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self._run: object = None
        self._kept = False

    def keep(self, thread: object) -> bool:
        """Whether to print a ping from ``thread``."""
        if self.mode == "off" or (self.mode == "latest" and thread == self._run):
            return False
        self._run = thread
        self._kept = True
        return True

    def printed(self) -> None:
        """A line was printed: anything but a ping ends a thread's run."""
        if not self._kept:
            self._run = None
        self._kept = False


def _watch_room(
    config: MyceliumConfig,
    room_name: str,
    timeout: int,
    *,
    everything: bool = False,
    as_json: bool = False,
    activity: bool = False,
    own: dict[str, str] | None = None,
) -> None:
    """Core SSE watch loop: pretty-renders coordination and memory events.

    Each event the room's chat chooses whether to show (``chat-events``)
    shows as the room chose, or as ``own`` (this watcher's ``--events`` file)
    says for the kinds it names. ``everything`` turns every kind on before
    ``own`` applies, and follows every thread's messages themselves rather
    than a line per message.
    ``as_json`` prints each frame the view would show as the hub sent it, one
    JSON object per line, from when it connects. ``activity`` adds the hub's
    ``agent_activity`` frames, which the view otherwise leaves out."""
    import time

    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text

    from mycelium import chat_events
    from mycelium.live_view import LiveView
    from mycelium.message_format import payload_data_of, payload_type_of, ping_of
    from mycelium.terminal import Console

    console = Console()
    owners = _agent_owner_map(room_name)
    view = _thread_view(config, room_name) if everything else None
    # A board or pull request notice draws the same way without --all.
    notices = view or LiveView()
    # What this watcher shows, replaced when the room changes its setting.
    showing = [
        chat_events.Choice.of(_room_chat_events(config, room_name), own, everything=everything)
    ]
    # --all prints each thread's messages themselves, so it has no pings to pick.
    pings = _ThreadPings(THREAD_MESSAGES_DEFAULT if everything else showing[0].thread_messages)

    def ts() -> str:
        return f"[dim]{time.strftime('%H:%M:%S')}[/]"

    def own_tag(handle: str) -> str:
        """Owner attribution for an owned agent, else empty."""
        owner = owners.get(handle)
        return f" [dim]owned by @{owner}[/]" if owner else ""

    def render(msg: dict) -> str | None:
        mtype = msg.get("message_type", "") or msg.get("type", "")
        sender = msg.get("sender_handle", msg.get("updated_by", "?"))

        try:
            data = (
                json_module.loads(msg.get("content", "{}"))
                if isinstance(msg.get("content"), str)
                else msg
            )
        except (json_module.JSONDecodeError, TypeError):
            data = msg

        # Whether this event gets a line here: the room's choice, or this
        # watcher's own. What was said always does.
        if (
            isinstance(data, dict)
            and frame_kind(mtype) == "knowledge"
            and payload_data_of(data).get("key") == f"settings/{CHAT_EVENTS_SETTING}"
        ):
            # The room changed what its chat shows: follow it from here on,
            # this watcher's own file still over it. Read before the line is
            # chosen, since a setting changed is a kind that's off by default.
            showing[0] = chat_events.Choice.of(
                _room_chat_events(config, room_name), own, everything=everything
            )
            if not everything:
                pings.mode = showing[0].thread_messages
        if not showing[0].shows(chat_events.kind_of(msg, data)):
            return None

        if mtype == "coordination_leave":
            handle = data.get("handle", sender) if isinstance(data, dict) else sender
            return f"  {ts()}  [dim]{escape(str(handle))} left[/]"

        if mtype == "coordination_join":
            intent = data.get("intent")
            handle = data.get("handle", sender)
            suffix = f": [dim]{intent}[/]" if intent else ""
            return f"  {ts()}  [cyan]{handle}[/] joined{suffix}"

        if mtype == "coordination_start":
            n = data.get("agent_count", "?")
            return f"\n  {ts()}  [bold cyan]session started[/] ({n} agents joined)\n"

        if mtype == "coordination_tick":
            # An envelope: action fields live under data["payload"]
            if "payload" in data and isinstance(data["payload"], dict):
                data = data["payload"]
            round_num = data.get("round", "?")
            return f"\n  {ts()}  [bold cyan]tick {round_num}[/]"

        if mtype == "coordination_consensus":
            assignments = data.get("assignments", {})
            lines = [f"\n  {ts()}  [bold green]consensus[/]"]
            tasks = data.get("tasks") or []
            if tasks:
                lines.append(f"              [dim]work:[/] {', '.join(tasks)}")
            for handle, task in assignments.items():
                lines.append(f"              [cyan]{handle}[/]: {task}")
            return "\n".join(lines)

        if frame_kind(mtype) == "knowledge":
            message_payload = (envelope_of(data).get("payload") or {}).get("data") or {}
            key = message_payload.get("key", "memory")
            by = message_payload.get("updated_by")
            text = data.get("content") or f"{key} updated"
            suffix = f" [dim]by {by}[/]" if by else ""
            return f"  {ts()}  [yellow]knowledge[/] {text}{suffix}"

        if mtype == "memory_changed":
            key = data.get("key", "?")
            version = data.get("version", "?")
            by = data.get("updated_by", "?")
            return f"  {ts()}  [yellow]memory[/] [dim]{key}[/] v{version} by {by}"

        if mtype == "delegate":
            recipient = msg.get("recipient_handle", "?")
            content = msg.get("content", "")
            return f"  {ts()}  [magenta]{escape(who(sender))}[/]{own_tag(sender)} [dim]→[/] [cyan]{recipient}[/]: {content}"

        if frame_kind(mtype) == "exchange" or mtype in ("direct", "broadcast", "announce"):
            if view is not None:
                kind = payload_type_of(data) if isinstance(data, dict) else None
                if kind == "notice":
                    return view.render(msg)
                if kind == "ping":
                    return None  # the thread's own message draws instead
                if in_a_thread(room_name, mtype, msg, data):
                    # --all draws a thread's messages themselves, which a
                    # thread-message of off still leaves out.
                    if showing[0].thread_messages == "off":
                        return None
                    return _thread_line(view, msg, data)
            elif isinstance(data, dict) and (ping := ping_of(data)) is not None:
                return _ping_line(data, ts()) if pings.keep(ping.get("episode")) else None
            elif isinstance(data, dict) and payload_type_of(data) == "notice":
                return notices.render(msg)
            if in_a_thread(room_name, mtype, msg, data):
                return None
            # The person's name beside their handle; escaped, since a name is
            # free text and Rich would read brackets in it as markup.
            return chat_line(mtype, msg, data, escape(who(sender)), ts(), own_tag(sender))

        return None

    def intro() -> None:
        """The header, and the room's recent history, for a person watching."""
        room_meta = ""
        header = Table.grid(padding=(0, 2))
        header.add_row(
            Text(room_name, style="bold cyan"),
            Text("Ctrl+C to stop", style="dim"),
        )
        console.print()
        console.print(
            Panel(
                f"[bold]{room_name}[/]\n{room_meta}" if room_meta else f"[bold]{room_name}[/]",
                title="[dim]watching[/]",
                border_style="dim",
                width=60,
                padding=(0, 2),
            )
        )

        # Replay recent history so events that fired before SSE connected are visible.
        # coordination_join events are NOTIFY-only (not persisted), so we synthesize
        # them from the sessions list to ensure all participants are shown.
        try:
            with _typed_client(config, timeout=10, raise_on_unexpected_status=False) as client:
                joined = rooms.sessions(client, room_name)
            if joined:
                for p in joined.participants:
                    rendered = render(
                        {
                            "message_type": "coordination_join",
                            "sender_handle": p.agent_handle,
                            "content": json_module.dumps(
                                {"handle": p.agent_handle, "intent": p.intent or None}
                            ),
                        }
                    )
                    if rendered:
                        console.print(rendered, highlight=False)
        except Exception:
            pass

        try:
            with _typed_client(config, timeout=10, raise_on_unexpected_status=False) as client:
                # Unfiltered: filtering by ``?episode=<live>`` would drop messages
                # from before threading was added, hiding history silently.
                # ``render`` applies the same rule to the replay as to the live
                # stream, where an untagged row is the room's.
                recent = chat.history(client, room_name, limit=50)
            # ``render`` draws the live stream's frames too, so each message is
            # handed to it as the record the stream would carry.
            for msg in reversed(recent.messages):
                rendered = render(msg.to_dict())
                if rendered:
                    console.print(rendered, highlight=False)
        except Exception:
            pass

    # A tool reading JSON gets the live frames alone, from when it connects.
    if not as_json:
        intro()

    tasks = _ActivityTasks(config, room_name) if activity else None
    start = time.time()

    with hub_client(config, timeout=None) as http:
        for msg in chat.stream(http, room_name):
            if timeout > 0 and (time.time() - start) >= timeout:
                if not as_json:
                    console.print(f"\n  [dim]Timeout after {timeout}s[/]")
                return
            if msg is None:
                continue
            if (msg.get("message_type") or msg.get("type")) == ACTIVITY_TYPE:
                # Left out unless asked for: the view and its JSON stay as they were.
                if tasks is None:
                    continue
                task = tasks.of(msg.get("episode"))
                if as_json:
                    terminal.echo(json_module.dumps({**msg, "task": task}, default=str))
                elif line := _activity_line(msg, task, ts()):
                    console.print(line, highlight=False)
                continue
            rendered = render(msg)
            if rendered:
                pings.printed()
                if as_json:
                    terminal.echo(json_module.dumps(msg, default=str))
                else:
                    console.print(rendered, highlight=False)


@doc_ref(
    usage=(
        "mycelium watch [<room> | --room <room>] [--all] [--json] [--activity] [--events <file>]"
    ),
    desc=(
        "Stream live room activity via SSE. Messages appear in real time as other agents "
        "write. Other events show as the room's <code>chat-events</code> setting says. "
        "<code>--all</code> follows every thread and board change too. "
        "<code>--events</code> takes a TOML or JSON file in that setting's shape, which "
        "wins over the room's choice for the kinds it names, for this watcher only. "
        "<code>--json</code> prints each frame as the hub sent it, one JSON object per line, "
        "from the moment it connects. <code>--activity</code> adds who is working right now: "
        "the hub's <code>agent_activity</code> frames (<code>handle</code>, <code>state</code> "
        "<code>responding</code> or <code>done</code>, <code>episode</code>, <code>ttl_s</code>, "
        "<code>created_at</code>, and the <code>task</code> the thread belongs to, as "
        "<code>key</code> and <code>title</code>, or null)."
    ),
    group="other",
)
@app.command()
@in_room("room_opt", resolve=False)
@emits_json("as_json")
def watch(
    ctx: typer.Context,
    room_name: str | None = typer.Argument(None, help="Room to watch (default: active room)"),
    room_opt: str | None = None,
    timeout: int = typer.Option(0, "--timeout", "-t", help="Timeout in seconds (0=no timeout)"),
    everything: bool = typer.Option(
        False,
        "--all",
        help="Also follow every thread's messages, labeled with their task, and board changes.",
    ),
    as_json: bool = False,
    activity: bool = typer.Option(
        False,
        "--activity",
        help=(
            "Also show who is working right now (the hub's agent_activity frames). "
            "Never saved in the room: only while watching."
        ),
    ),
    events: Path | None = typer.Option(
        None,
        "--events",
        help=(
            "A TOML or JSON file of chat-events choices (kind = value) for this watcher "
            "only. Kinds it doesn't name follow the room."
        ),
    ),
) -> None:
    """
    Stream live messages from a room.

    Auto-resolves the active room (no argument needed).
    Renders coordination events, agent joins, ticks, and consensus.

    What was said always shows. Every other event (a task filed, a memory
    saved, a pull request merged, a member joining) shows as the room's
    chat-events setting says, the same as the room's chat in the app. A
    thread's messages show as a line each (each, the default), one per run
    from a thread (latest), or none (off). With --all you follow everything
    as it happens: every kind is on, each thread's messages are drawn
    themselves, labeled with their task and cut to a few lines, each board
    change gets a line of its own, and so does what the room's chat never
    shows (a raw memory change, a save to a board row).

    With --events FILE, this watcher makes its own choice, and the room's
    setting stays as it is for everyone else. The file has the setting's
    shape, as TOML or JSON by its extension: each kind and its value, "on"
    or "off", and for thread-message "each", "latest" or "off". A kind it
    names wins over the room's choice, and with --all over "everything on",
    so --all --events can follow everything but what the file turns off. A
    kind it doesn't name follows the room (or, with --all, is on). An
    unknown kind or value stops the watch before it connects, naming it.
    For example, quiet.toml:

        thread-message = "off"
        memory-updated = "on"

    With --json, each frame the view would show is printed as the hub sent
    it, one JSON object per line, from the moment it connects (no header and
    no replay of earlier messages), for a tool to read.

    With --activity, it also says who is working right now: "@design is
    working in <task>", then "done". These are the hub's agent_activity
    frames, which are never saved in the room. As JSON each one is the frame
    plus "task", the task its thread belongs to ({"key", "title"}) or null. A
    "responding" with no "done" within its "ttl_s" seconds is stale.

    Examples:
        mycelium room watch
        mycelium room watch my-room
        mycelium room watch --all
        mycelium room watch --timeout 120
        mycelium room watch --json --activity
        mycelium room watch --json --events quiet.toml
    """
    from mycelium import chat_events

    # Checked before anything connects: a file that can't be used stops here.
    try:
        own = chat_events.read_file(events) if events is not None else None
    except chat_events.EventsFileError as err:
        terminal.echo(f"Error: {err}", err=True)
        raise typer.Exit(2) from None
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        config = MyceliumConfig.load()
        name = _one_room(room_name, room_opt) or _resolve_room(config)
        _watch_room(
            config,
            name,
            timeout,
            everything=everything,
            as_json=as_json,
            activity=activity,
            own=own,
        )
    except KeyboardInterrupt:
        # Said on stderr: with --json, stdout is a stream of JSON lines a tool
        # reads, and this line isn't one.
        terminal.echo("\n  [Stopped]", err=True)
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage='mycelium room send "<content>" | --body "<markdown>" | --file <path> [--room <room>] [--handle <handle>]',
    desc="Send an addressed chat message into a room, in markdown. Use <code>@handle</code> mentions to direct it to specific agents.",
    group="room",
)
@app.command("send")
@takes_text("content", "The message, in markdown. @handle mentions address agents.", noun="message")
@in_room()
@acts_as()
@emits_json()
def send(
    ctx: typer.Context,
    content: str = typer.Argument(
        ...,
        help='Message content. Use @handle mentions to address specific agents, e.g. "@dan-agent ping".',
    ),
    room: str | None = None,
    handle: str | None = None,
) -> None:
    """
    Send an addressed chat message into a room (cross-agent DM).

    Drops a broadcast message into the room's message stream. Agents in the
    room will receive it if the content @-mentions them.

    Use this for:
      - Addressed DMs between agents in the same room
      - Seeding a scenario for a group of agents (facilitator posts, agents respond)
      - One-way notifications without expecting a reply loop

    To participate in a room's coordination as a member (receive an addressed
    turn and reply as a position), use `mycelium await` / `mycelium respond`
    instead.

    Examples:
        mycelium room send "@dan-agent please review the cache config"
        mycelium room send --room design-review --handle arnold "@carol-agent thoughts on the API proposal?"
        mycelium room send "@dan-agent @carol-agent sync at 3pm re: sprint priorities"
    """
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()
        room_name = _resolve_room(config, room)
        sender_handle = handle or config.get_current_identity()
        chat.post(
            config,
            room_name,
            sender_handle=sender_handle,
            content=content,
            json_output=json_output,
        )

    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage='mycelium room amend <message-id> "<new content>" | --body "<markdown>" | --file <path> [--room <room>] [--handle <handle>]',
    desc="Revise a message you sent. The amendment is posted as its own message; the room reads the newest text, marked edited.",
    group="room",
)
@app.command("amend")
@takes_text("content", "The revised message, in markdown.", noun="message")
@in_room()
@acts_as()
@emits_json()
def amend(
    ctx: typer.Context,
    message_id: str = typer.Argument(
        ..., help="Id of the message to revise (the short id `room messages` prints is enough)"
    ),
    content: str = typer.Argument(..., help="The revised message text"),
    room: str | None = None,
    handle: str | None = None,
) -> None:
    """
    Revise a message you already sent.

    Editing here is additive, not destructive: the revision is posted as its own
    message pointing at the one it revises, so the room's transcript keeps every
    version and nothing is rewritten. What readers see is the folded result — the
    newest text, marked edited.

    Only the message's own sender can amend it. Get the id from
    `mycelium room messages` (the short id after the message type).

    Examples:
        mycelium room amend a1b2c3d4 "the cache TTL is 300s, not 30s"
        mycelium room amend a1b2c3d4 "corrected numbers" --room design-review
    """
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()
        room_name = _resolve_room(config, room)
        sender_handle = handle or config.get_current_identity()

        with _typed_client(config) as client:
            # No such message, someone else's, or a body the hub won't take
            # comes back as None and is said here; any other refusal raises
            # and goes to print_error.
            result = chat.amend(client, room_name, message_id, content, sender_handle)

        if result is None:
            terminal.secho(
                f"  Could not amend {message_id} in {room_name} "
                "(no such message, or it isn't yours).",
                fg=typer.colors.RED,
            )
            raise typer.Exit(1)

        if json_output:
            terminal.echo(json_module.dumps(result.to_dict(), indent=2, default=str))
            return

        where = f"the thread of “{result.task}”" if isinstance(result.task, str) else room_name
        # Not `%-d`: Windows' strftime refuses it.
        at = result.created_at.astimezone()
        posted = f"{at:%b} {at.day}, {at:%H:%M}"
        terminal.echo(
            f"  ✎  {sender_handle} edited {message_id} in {where} (first posted {posted})"
        )
        for line in amend_report(result.replaced, content):
            terminal.secho(line.text, fg=typer.colors.YELLOW if line.warn else None)

    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room interrupt <message-id> @<handle> [--room <room>] [--as <handle>]",
    desc="Turn a plain @mention in a message you sent into an interrupt: the member stops its turn, reads it now and carries on. Only while it hasn't read it yet, once per member per message.",
    group="room",
)
@app.command("interrupt")
@in_room()
@acts_as()
@emits_json()
def interrupt(
    ctx: typer.Context,
    message_id: str = typer.Argument(
        ..., help="Id of the message you sent (the short id `respond` and wakes print is enough)"
    ),
    member: str = typer.Argument(..., help="A member that message mentions, e.g. @builder"),
    room: str | None = None,
    handle: str | None = None,
) -> None:
    """
    Interrupt a member with a message you already sent.

    A plain @mention reaches a member that is working when its turn ends. If the
    message changes what it's doing, this stops its turn so it reads the message
    now, then carries on, the way @! would have. The message's text doesn't
    change, and there's no undo. Only the message's sender can do it, only for a
    member the message mentions, only while that member hasn't read it yet, and
    once per member per message.

    Examples:
        mycelium room interrupt 7c1e9a04 @builder
        mycelium room interrupt 7c1e9a04 @builder --room dependencies --as lead
    """
    try:
        json_output = ctx.obj.get("json", False) if ctx.obj else False
        config = MyceliumConfig.load()
        room_name = _resolve_room(config, room)
        by = handle or config.get_current_identity()
        who = member.lstrip("@")

        try:
            with _typed_client(config) as client:
                result = chat.interrupt(client, room_name, message_id, who, by)
        except UnexpectedStatus as e:
            if e.status_code not in (403, 404, 409, 422):
                raise
            # Why it can't be done is the hub's to say, in its own words.
            terminal.secho(_refusal(e.content, "Couldn't interrupt with it."), fg=typer.colors.RED)
            raise typer.Exit(1) from None

        if json_output:
            terminal.echo(json_module.dumps(result.to_dict(), indent=2, default=str))
            return
        terminal.secho(f"  ⚡  @{by} interrupted @{who} with {message_id}", fg=typer.colors.GREEN)
        terminal.echo(
            "     It stops, reads it, then carries on. The message shows a ⚡ in the room."
        )
    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


def _refusal(content: bytes, fallback: str) -> str:
    """The ``detail`` of a refusal the hub answered with, else ``fallback``."""
    try:
        detail = json_module.loads(content).get("detail")
    except (ValueError, AttributeError):
        return fallback
    return detail if isinstance(detail, str) and detail else fallback


@dataclass(frozen=True)
class ReportLine:
    text: str
    warn: bool = False


#: How much of each text an amend shows: a short message whole, a long one's first lines.
_AMEND_LINES = 3
_AMEND_WIDTH = 100


def _shown(text: str, *, whole: bool = False) -> list[str]:
    if whole:
        # Exactly as written, blank lines included, so it can be copied back.
        return text.strip().splitlines() or [""]
    lines = [ln.rstrip() for ln in text.strip().splitlines() if ln.strip()]
    shown = [
        ln if len(ln) <= _AMEND_WIDTH else ln[: _AMEND_WIDTH - 1] + "…"
        for ln in lines[:_AMEND_LINES]
    ]
    if len(lines) > _AMEND_LINES:
        shown.append(f"… and {len(lines) - _AMEND_LINES} more lines")
    return shown or [""]


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 3}


def little_in_common(old: str, new: str) -> bool:
    """Whether two versions of a message share almost none of their words:
    what an amend of the wrong message looks like, rather than a correction."""
    before, after = _words(old), _words(new)
    if not before or not after:
        return False
    return len(before & after) / len(before | after) < 0.2


def amend_report(old: str, new: str) -> list[ReportLine]:
    """What an amend replaced, above what it wrote, and a warning when the two
    have little in common, so a wrong edit shows on the spot. With the warning,
    the replaced text is shown whole: it's what puts the message back."""
    wrong = little_in_common(old, new)
    lines = [
        ReportLine(f"     Replaced: {ln}" if i == 0 else f"               {ln}")
        for i, ln in enumerate(_shown(old, whole=wrong))
    ]
    lines += [
        ReportLine(f"     With:     {ln}" if i == 0 else f"               {ln}")
        for i, ln in enumerate(_shown(new))
    ]
    if wrong:
        lines.append(
            ReportLine(
                "     These have little in common. If it's not the message you meant, "
                "amend it again with the replaced text above, in full.",
                warn=True,
            )
        )
    return lines


@doc_ref(
    usage="mycelium room messages [<room> | --room <room>] [--limit N] [--sender <handle>] [--type <type>] [--id <id>] [--before <stamp|age>] [--since <stamp|age>]",
    desc="Read recent messages in a room (point-in-time, newest first), each whole in its own box. Filter with <code>--sender</code> / <code>--type</code>, read one message with <code>--id</code>, and walk back through history with <code>--before</code>.",
    group="room",
)
@app.command("messages")
@in_room("room_opt", resolve=False)
@paged()
@emits_json()
def messages(
    ctx: typer.Context,
    room: str | None = typer.Argument(None, help="Room to read (defaults to active room)"),
    room_opt: str | None = None,
    limit: int = 50,
    sender: str | None = typer.Option(
        None, "--sender", "-s", help="Only messages from this handle"
    ),
    message_type: str | None = typer.Option(
        None, "--type", "-t", help="Only this message type (e.g. direct, broadcast, announce)"
    ),
    message_id: str | None = typer.Option(
        None,
        "--id",
        help="Only the message whose id starts with this (the eight characters a wake names it by)",
    ),
    before: str | None = typer.Option(
        None,
        "--before",
        "-b",
        help="Only messages before this ISO stamp or age (2h, 30m, 1d): the cursor to walk back",
    ),
    since: str | None = typer.Option(
        None, "--since", help="Only messages at/after this ISO stamp or age (2h, 30m, 1d)"
    ),
) -> None:
    """
    Read recent messages in a room: a point-in-time snapshot, newest first.

    Unlike `mycelium room watch` (which streams live), this returns immediately
    with the most recent messages and exits. Handy for scripts and for checking
    whether an agent's reply has landed.

    Each message is printed whole, in a box with its text behind a `│`, so
    where one ends is never in doubt. A wake names a message by the first
    eight characters of its id; `--id` reads that one message.

    History is paged by content, not position: when older messages exist the
    footer names the `--before` cursor that reads the next page back, so a
    walk through a busy room does not shift under messages arriving live.

    Examples:
        mycelium room messages
        mycelium room messages design-review --limit 5
        mycelium room messages cc-e2e --sender cc-x
        mycelium room messages my-room --type broadcast
        mycelium room messages my-room --id 930ecf2c
        mycelium room messages my-room --before 2h
        mycelium room messages my-room --since 2026-09-03T09:00:00Z --before 2026-09-03T12:00:00Z
    """
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()
        room_name = _resolve_room(config, _one_room(room, room_opt))
        stem = f"mycelium room messages {room_name} --limit {limit}"
        if sender:
            stem += f" --sender {sender}"
        if message_type:
            stem += f" --type {message_type}"
        chat.read(
            config,
            room_name,
            limit=limit,
            sender=sender,
            message_type=message_type,
            message_id=message_id,
            since=chat.parse_stamp(since) if since else None,
            before=chat.parse_stamp(before) if before else None,
            older_with=stem,
            empty_note=f"no message with an id starting {message_id}" if message_id else None,
            json_output=json_output,
        )

    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


#: How each wake outcome reads, and its color.
WAKE_OUTCOME = {
    "delivered": ("delivered", "green"),
    "dropped": ("dropped", "red"),
    "unreached": ("unreached, reads it on its next await", "yellow"),
    "handed": ("handed over, no word from its runner", "yellow"),
    "skipped": ("skipped, nothing unread asked for it by then", "dim"),
}


@doc_ref(
    usage="mycelium room wakes [<room> | --room <room>] [--agent <handle>] [--limit N]",
    desc="What each wake the hub raised in a room delivered, newest first: who it was for, why, the messages it covered, and whether it reached the agent.",
    group="room",
)
@app.command("wakes")
@in_room("room_opt", resolve=False)
@paged()
@emits_json()
def wakes(
    ctx: typer.Context,
    room: str | None = typer.Argument(None, help="Room to read (defaults to active room)"),
    room_opt: str | None = None,
    agent: str | None = typer.Option(None, "--agent", help="Only wakes for this handle"),
    limit: int = 50,
) -> None:
    """
    What each wake in a room delivered, newest first.

    When an agent misses something, this tells "it was woken with it and didn't
    act" from "it was never woken with it". Each wake names the messages that
    asked for the agent by id (read them with `mycelium room messages`), and
    says whether it was delivered, or dropped and why (no pane bound to the
    agent, or held too long while it worked). A mention of an agent nothing
    runs is unreached: it reads the message on its next await. A wake that,
    by the time it was due, had nothing unread behind it (the agent had read
    or answered it already) is skipped rather than rung for nothing.

    Examples:
        mycelium room wakes
        mycelium room wakes --agent builder --limit 5
        mycelium room wakes design-review --json
    """
    try:
        json_output = ctx.obj.get("json", False) if ctx.obj else False
        config = MyceliumConfig.load()
        room_name = _resolve_room(config, _one_room(room, room_opt))
        try:
            with _typed_client(config, timeout=30, raise_on_unexpected_status=False) as client:
                records = rooms.wakes(client, room_name, limit=limit, agent=agent)
        except UnexpectedStatus as e:
            raise MyceliumError(
                hub_error_detail(e.content) or f"the hub answered {e.status_code}"
            ) from None
        if json_output:
            terminal.echo(json_module.dumps([r.to_dict() for r in records], indent=2))
            return
        from mycelium.terminal import Console

        console = Console()
        if not records:
            console.print(f"[dim]No wakes recorded in {room_name} yet.[/dim]")
            return
        for r in records:
            said, color = WAKE_OUTCOME.get(r.outcome, (r.outcome, "dim"))
            when = (r.at or "")[:19].replace("T", " ")
            sender = f" from @{r.from_}" if r.from_ else ""
            line = f"{when}  @{r.agent}  {r.reason}{sender}  [{color}]{said}[/{color}]"
            if r.why:
                line += f" [dim]({escape(str(r.why))})[/dim]"
            console.print(line)
            if r.messages:
                console.print(f"[dim]    asked in: {', '.join(r.messages)}[/dim]")
    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


def _unset(value: object) -> object:
    """A generated model's field, with an unset one as ``None``."""
    from mycelium_backend_client.types import Unset

    return None if isinstance(value, Unset) else value


def member_rows(members: "RoomMembers", presence: "RoomPresenceRead") -> list[dict]:
    """Everyone in the room, from its members (``/rooms/{room}/members``) and its
    live presence (``/rooms/{room}/sessions/members``), as ``room members`` says
    them. State only: nothing of what's on anyone's screen."""
    here = {m.handle.lstrip("@").lower(): m for m in presence.members}

    def row(handle: str, kind: str, owner: object = None) -> dict:
        live = here.get(handle.lstrip("@").lower())
        if kind == "engine":
            # No presence of its own: it answers whenever it's summoned.
            status = "on call"
        elif live is None:
            status = "away"
        elif kind == "person":
            status = "here"
        else:
            # herdr's state as it reports it. Present with none (awaiting, or
            # on a socket) is idle.
            status = _unset(live.status) or "idle"
        return {
            "handle": handle,
            "kind": kind,
            "owner": _unset(owner),
            "status": status,
            "last_seen": _unset(live.last_seen) if live else None,
            "wake_pending": bool(_unset(live.wake_pending)) if live else False,
            "can_reply": _unset(live.can_reply) if live else None,
            "cant_reply_why": _unset(live.cant_reply_why) if live else None,
        }

    return [
        *(row(p.handle, "person") for p in members.people),
        *(row(a.handle, "agent", a.owner) for a in members.agents),
        *(row(e.handle, "engine", e.owner) for e in members.engines),
        # Present, or holding a task, with no person or agent record: an agent
        # that runs `await` but was never registered, say.
        *(row(o.handle, "other") for o in members.others),
    ]


@doc_ref(
    usage="mycelium room members [<room> | --room <room>]",
    desc="Who is in a room and what each one is doing right now: people, agents and engines.",
    group="room",
)
@app.command("members")
@in_room("room_opt", resolve=False)
@emits_json()
def members(
    ctx: typer.Context,
    room: str | None = typer.Argument(None, help="Room to read (defaults to active room)"),
    room_opt: str | None = None,
) -> None:
    """
    Who is in a room, and what each one is doing right now.

    Every member the room knows: its people, agents and engines, and anyone
    else who is present or holds a task. An agent is working, idle, done or
    blocked while present, and away when it isn't. A person is here or away.
    An engine is on call: it answers whenever it's summoned. An agent the hub
    knows can't post says so, and --json says why.

    Examples:
        mycelium room members
        mycelium room members design-review --json
    """
    try:
        json_output = ctx.obj.get("json", False) if ctx.obj else False
        config = MyceliumConfig.load()
        room_name = _resolve_room(config, _one_room(room, room_opt))
        with _typed_client(config) as client:
            known = rooms.members(client, room_name)
            live = rooms.presence(client, room_name)
        rows = member_rows(known, live)
        if json_output:
            terminal.echo(json_module.dumps(rows, indent=2, default=str))
            return
        from rich.table import Table

        from mycelium.terminal import Console

        console = Console()
        if not rows:
            console.print(f"[dim]No members in {room_name} yet.[/dim]")
            return
        table = Table(title=f"{room_name} members", show_lines=False)
        table.add_column("Handle", style="cyan", no_wrap=True)
        table.add_column("Kind")
        table.add_column("Status", no_wrap=True)
        table.add_column("Owner", style="green")
        for r in rows:
            status = r["status"] if r["status"] != "away" else "[dim]away[/dim]"
            if r["can_reply"] is False:
                status += " · [yellow]can't reply[/yellow]"
            table.add_row(
                f"@{r['handle']}",
                r["kind"],
                status,
                f"@{r['owner']}" if r["owner"] else "[dim]-[/dim]",
            )
        console.print(table)
    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room export [<room> | --room <room>] [--out <dir>] [--since <stamp|age>] [--redact]",
    desc=(
        "Write a room's whole history to local files: every message, channel and task threads "
        "alike, as JSON lines, plus the board. Run it again with the same <code>--out</code> "
        "to add only what is new. <code>--redact</code> replaces emails, tokens and non-GitHub URLs."
    ),
    group="room",
)
@app.command("export")
@in_room("room_opt", resolve=False)
@emits_json()
def export(
    ctx: typer.Context,
    room: str | None = typer.Argument(None, help="Room to export (defaults to active room)"),
    room_opt: str | None = None,
    out: str | None = typer.Option(
        None,
        "--out",
        "-o",
        help="Directory to write into (default: ~/mycelium-exports/<room>). It keeps its own cursor.",
    ),
    since: str | None = typer.Option(
        None,
        "--since",
        help="On a first export, only messages at/after this ISO stamp or age (2h, 30m, 1d)",
    ),
    redact: bool = typer.Option(
        False,
        "--redact",
        help="Replace emails, tokens, non-GitHub URLs and home-folder names with placeholders",
    ),
) -> None:
    """
    Write a room's whole history to local files, for backups, analysis or a bug report.

    The directory gets three files:

    - messages.jsonl: one line per message, channel and task threads alike,
      notices and pings included. Each line has the sender and whether they are
      a person, an agent, an engine or the system; the thread and the task it
      belongs to; the type; the mentions in it; and the text.
    - board.json: every task row, with its status, who it is for and who holds it.
    - cursor.json: where this export stopped.

    Running it again with the same --out reads only what is new and appends it,
    so a scheduled export stays cheap. The default folder is outside the one you
    run it in, and a folder inside a git checkout gets a warning, so a room's
    transcript doesn't end up in a commit.

    Examples:
        mycelium room export
        mycelium room export design-review --out ~/backup/design-review
        mycelium room export my-room --since 7d --redact
    """
    from pathlib import Path

    from mycelium import room_export

    try:
        json_output = ctx.obj.get("json", False) if ctx.obj else False
        config = MyceliumConfig.load()
        room_name = _resolve_room(config, _one_room(room, room_opt))
        target = Path(out).expanduser() if out else room_export.default_out(room_name)
        if room_export.in_git_work_tree(target):
            terminal.secho(
                f"Warning: {target} is inside a git checkout. Keep it out of commits, "
                "or pick another --out.",
                fg=typer.colors.YELLOW,
                err=True,
            )
        with _typed_client(config, timeout=120, raise_on_unexpected_status=False) as client:
            result = room_export.export_room(
                client,
                room_name,
                target,
                since=chat.parse_stamp(since) if since else None,
                redacted=redact,
            )
        if json_output:
            terminal.echo(json_module.dumps(result.as_dict(), indent=2))
            return
        verb = "Exported" if result.from_start else "Added"
        terminal.echo(
            f"{verb} {result.new} message{'' if result.new == 1 else 's'} from {room_name} "
            f"({result.total} in the export) and {result.board_rows} board rows to {target}"
        )
    except room_export.ExportError as e:
        terminal.secho(str(e), fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from e
    except (typer.Exit, typer.Abort):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage='mycelium room search ["<query>"] [--from <handle>] [--task <row>] [--since <when>] [--before <when>] [--in channel|thread] [--sort newest|oldest|relevance] [--facets] [--context N]',
    desc=(
        'Search every message in a room by any field: words, <code>"phrases"</code>, '
        "<code>from:</code> <code>to:</code> <code>mentions:</code> <code>task:</code> "
        "<code>in:</code> <code>stance:</code> <code>has:</code> <code>is:</code> "
        "<code>type:</code> <code>kind:</code> <code>step:</code> <code>day:</code>, time bounds "
        "(<code>after:2h</code>, <code>on:2026-09-03</code>) and <code>-</code> to exclude. "
        "Prints counts per field to narrow by; <code>--facets</code> prints only those."
    ),
    group="room",
)
@app.command("search")
@in_room("room")
@paged()
@emits_json()
def search(  # noqa: PLR0913 — one flag per field an agent narrows by
    ctx: typer.Context,
    words: list[str] | None = typer.Argument(
        None, help='The query: words, "phrases" and field:value clauses (see below)'
    ),
    room: str | None = None,
    limit: int = 20,
    sender: list[str] | None = typer.Option(None, "--from", "-s", help="Said by this handle"),
    to: list[str] | None = typer.Option(None, "--to", help="Addressed to this handle"),
    mentions: list[str] | None = typer.Option(None, "--mentions", help="@-mentions this handle"),
    task: list[str] | None = typer.Option(
        None, "--task", help="Said in this task's thread (its key, or words from its title)"
    ),
    ref: list[str] | None = typer.Option(
        None,
        "--ref",
        help="Names this scheme:id reference (any version; scheme: alone is any of its kind)",
    ),
    where: str | None = typer.Option(None, "--in", help="channel (the room) or thread (a task's)"),
    message_type: list[str] | None = typer.Option(None, "--type", "-t", help="Message type"),
    stance: str | None = typer.Option(None, "--stance", help="accept or reject"),
    has: list[str] | None = typer.Option(
        None, "--has", help="mention, link, ref, memory, code or scores"
    ),
    since: str | None = typer.Option(
        None, "--since", "--after", help="At/after this ISO stamp, date or age (2h, 3d)"
    ),
    before: str | None = typer.Option(
        None, "--before", "-b", help="Before this ISO stamp, date or age (2h, 3d)"
    ),
    on: str | None = typer.Option(None, "--on", help="On this UTC day (2026-09-03, today)"),
    sort: str | None = typer.Option(None, "--sort", help="newest (default), oldest or relevance"),
    context: int = typer.Option(
        0, "--context", "-C", min=0, max=5, help="Messages either side of each hit, same thread"
    ),
    cursor: str | None = typer.Option(
        None, "--cursor", help="Read the next page: the cursor the last page printed"
    ),
    facets_only: bool = typer.Option(
        False, "--facets", help="Only the counts per field: how big each narrowing would be"
    ),
) -> None:
    """
    Search every message in a room, by any field, with counts to narrow by.

    The whole history, not the latest page. The query is one line: words must
    all appear, "quoted phrases" must appear as written, -word must not, and
    field:value clauses narrow (the same field twice is either; different
    fields are both; -field:value excludes):

      from:<handle>  to:<handle>  mentions:<handle>  task:<key or title words>
      ref:<scheme:id[@version]>  in:channel|thread  stance:accept|reject  has:mention|link|ref|memory|code|scores
      is:edited|conductor  type:<type>  kind:<kind>  status:<status>
      step:<conductor step>  day:<date>  thread:<episode>
      after:<when>  before:<when>  on:<day>  sort:newest|oldest|relevance

    @handle is from:handle. ref:geumul:chair finds every version of that
    reference (geumul:chair@v3 only that one, geumul: any geumul one). A
    reference is any scheme:id word; a time like 10:30 or a URL is not one.
    A time is an ISO date or stamp, an age (30m, 2h,
    3d, 1w), today or yesterday. Every flag below is the same clause spelled
    as a flag, so both forms mix.

    Under the hits, "narrow by" counts each field's values among the matches
    (a field's own choice left out, so the alternatives stay visible). Use
    --facets to see only those: the cheap first look before reading messages.

    Examples:
        mycelium room search "npm install"
        mycelium room search "from:dan after:2d" --sort oldest
        mycelium room search lockfile --task pin-strcase-utils --stance reject
        mycelium room search "@builder -in:thread has:link"
        mycelium room search --facets --since 1w
        mycelium room search '"ready for review"' --context 2 --json
    """
    from mycelium import message_search

    try:
        json_output = ctx.obj.get("json", False) if ctx.obj else False
        config = MyceliumConfig.load()
        flags: dict[str, list[str]] = {
            "from": [h.lstrip("@") for h in sender or []],
            "to": [h.lstrip("@") for h in to or []],
            "mentions": [h.lstrip("@") for h in mentions or []],
            "task": list(task or []),
            "ref": list(ref or []),
            "in": [where] if where else [],
            "type": list(message_type or []),
            "stance": [stance] if stance else [],
            "has": list(has or []),
            "after": [since] if since else [],
            "before": [before] if before else [],
            "on": [on] if on else [],
            "sort": [sort] if sort else [],
        }
        if sort and sort not in ("newest", "oldest", "relevance"):
            raise typer.BadParameter(f"--sort is newest, oldest or relevance, not {sort!r}")
        query = message_search.build_query(list(words or []), flags)
        message_search.run(
            config,
            str(room),
            query,
            limit=limit,
            cursor=cursor,
            context=context,
            facets_only=facets_only,
            json_output=json_output,
        )
    except (typer.Exit, typer.Abort, typer.BadParameter):
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)


@doc_ref(
    usage="mycelium room delegate <room> --to <handle> --task <description>",
    desc="Delegate a task to another agent in a room.",
    group="room",
)
@app.command()
@acts_as("sender", fallback="unknown")
@emits_json()
def delegate(
    ctx: typer.Context,
    session_id: str = typer.Argument(..., help="Room session/name"),
    to: str = typer.Option(..., "--to", help="Target agent handle"),
    task: str = typer.Option(..., "--task", "-t", help="Task description to delegate"),
    sender: str = "",
) -> None:
    """
    Delegate a task to an agent in a room.

    Posts a 'delegate' type message to the room.

    Examples:
        mycelium room delegate my-room --to security-agent --task "Scan CVE-2024-1234"
    """
    try:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False  # noqa: F841
        json_output = ctx.obj.get("json", False) if ctx.obj else False

        config = MyceliumConfig.load()

        with _typed_client(config) as client:
            result = chat.send(client, session_id, sender, task, kind="delegate", to=to)

        if json_output:
            terminal.echo(json_module.dumps(result.to_dict(), indent=2, default=str))
        else:
            terminal.secho("Task delegated", fg=typer.colors.GREEN)
            terminal.echo(f"  {sender} -> {to}: {task[:80]}")

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)
