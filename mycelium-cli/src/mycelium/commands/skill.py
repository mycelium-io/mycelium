# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Skill commands: the ``skills/`` memory namespace, promoted (#617).

A skill is just a memory: SKILL.md-style markdown + frontmatter at
``.mycelium/rooms/{room}/skills/<name>.md``. The same way ``decisions/`` memories
get a category view and ``agents/`` a members panel, the ``skills/`` namespace is
promoted into a skills surface. So skills are room-scoped, like memory, and a
skill is reachable as a memory too. Reads and writes resolve against the hub over
HTTP; a spoke keeps no local replica.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources
from pathlib import Path
from typing import Any

import httpx
import typer

from mycelium import identity, skills, terminal
from mycelium.cli_options import acts_as, emits_json, in_room, room_or_exit
from mycelium.client import hub_error_detail, typed_client
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref
from mycelium.terminal import Console
from mycelium.text_input import takes_text
from mycelium_backend_client.errors import UnexpectedStatus

app = typer.Typer(
    help="Create and browse a room's skills: SKILL.md-style markdown in the room's skills/ namespace. Skills back the chat composer's / trigger.",
    no_args_is_help=True,
)
console = Console()


def _get_client():
    """The shared authenticated OpenAPI client (see ``mycelium.client``)."""
    return typed_client()


def _hub_url() -> str:
    """The hub API URL this client resolves skills against."""
    return MyceliumConfig.load().server.api_url


@contextmanager
def _hub_session() -> Iterator[Any]:
    """Yield a hub client, reporting an unreachable hub instead of raising."""
    with _get_client() as client:
        try:
            yield client
        except httpx.HTTPError as exc:
            console.print(f"[red]Error:[/red] can't reach the hub at {_hub_url()}: {exc}")
            console.print(
                "[dim]Check the hub is running ('mycelium status'), or point "
                "server.api_url at it.[/dim]"
            )
            raise typer.Exit(1) from exc
        except UnexpectedStatus as exc:
            detail = hub_error_detail(exc.content)
            suffix = f": {detail}" if detail else "."
            console.print(
                f"[red]Error:[/red] hub at {_hub_url()} returned HTTP {exc.status_code}{suffix}"
            )
            raise typer.Exit(1) from exc


def _get_active_room(room: str | None) -> str:
    """The room to use, in ``caller.room``'s order."""
    return room_or_exit(MyceliumConfig.load(), room)


def _echo_json(data: Any) -> None:
    """Print ``data`` as JSON and nothing else, for ``--json``."""
    terminal.echo(json.dumps(data, indent=2, default=str))


@doc_ref(
    usage="mycelium skill set <name> [<body>] [--body <markdown>] [--file <path>] [--desc <text>]",
    desc="Create or update a skill (upsert) in a room's skills/ namespace. The body is markdown, from the positional argument, <code>--body</code>, or <code>--file</code> (<code>-</code> reads stdin).",
    group="skill",
)
@app.command(name="set")
@takes_text("body", "The skill's instructions, in markdown.", noun="skill body")
@in_room("room")
@acts_as("handle")
def skill_set(
    name: str = typer.Argument(..., help="Skill slug (kebab-case, e.g. 'summarize-room')"),
    body: str = typer.Argument(..., help="Skill body (prose / instructions)"),
    room: str | None = None,
    description: str = typer.Option(
        "", "--desc", "-d", help="One-line summary shown in listings and the composer"
    ),
    handle: str | None = None,
    tags: str | None = typer.Option(None, "--tags", "-t", help="Comma-separated tags"),
) -> None:
    """Create or upsert a skill in a room's skills/ namespace. Always upserts; version bumps."""
    room_name = _get_active_room(room)
    handle = identity.resolve_actor(MyceliumConfig.load(), override=handle)
    tag_list = [t.strip() for t in tags.split(",")] if tags else None

    with _hub_session() as client:
        skill = skills.save_skill(
            client,
            room_name,
            name=name,
            body=body,
            description=description,
            created_by=handle,
            tags=tag_list,
        )
        console.print(f"[green]Skill set:[/green] {room_name}/{name} (v{skill.version})")


@doc_ref(
    usage="mycelium skill ls",
    desc="List a room's skills, newest-updated first.",
    group="skill",
)
@app.command(name="ls")
@in_room("room")
@emits_json("as_json")
def skill_ls(room: str | None = None, as_json: bool = False) -> None:
    """List a room's skills from the hub."""
    room_name = _get_active_room(room)
    with _hub_session() as client:
        found = skills.list_skills(client, room_name).skills

    if as_json:
        _echo_json([s.to_dict() for s in found])
        return
    if not found:
        console.print("[dim]No skills found[/dim]")
        return

    console.print(f"[bold]Skills[/bold] ({len(found)})\n")
    for skill in found:
        desc = getattr(skill, "description", "") or ""
        console.print(
            f"[cyan]/{skill.name}[/cyan]  [dim]v{skill.version}  {skill.created_by}[/dim]"
        )
        if desc:
            console.print(f"  {desc}", markup=False)


@doc_ref(
    usage="mycelium skill get <name>",
    desc="Read a skill by name from a room.",
    group="skill",
)
@app.command(name="get")
@in_room("room")
@emits_json("as_json")
def skill_get(
    name: str = typer.Argument(..., help="Skill name"),
    room: str | None = None,
    as_json: bool = False,
) -> None:
    """Read a skill by name (from the hub)."""
    room_name = _get_active_room(room)
    with _hub_session() as client:
        try:
            skill = skills.get_skill(client, room_name, name)
        except UnexpectedStatus as exc:
            if exc.status_code == 404:
                console.print(f"[red]Not found:[/red] {name}")
                raise typer.Exit(1) from exc
            raise

    if as_json:
        _echo_json(skill.to_dict())
        return

    desc = skill.description or ""
    console.print(f"[cyan]/{skill.name}[/cyan]  [dim]v{skill.version}  {skill.created_by}[/dim]")
    if desc:
        console.print(desc, style="dim", markup=False)
    # The body is the author's text, not Rich markup: `[[key]]` links would vanish,
    # and Rich's wrapping would add line breaks the skill doesn't have.
    console.print(skill.body or "", markup=False, soft_wrap=True)


@doc_ref(
    usage="mycelium skill rm <name>",
    desc="Delete a skill from a room.",
    group="skill",
)
@app.command(name="rm")
@in_room("room")
def skill_rm(
    name: str = typer.Argument(..., help="Skill name"),
    room: str | None = None,
) -> None:
    """Delete a skill by name."""
    room_name = _get_active_room(room)
    with _hub_session() as client:
        if not skills.remove_skill(client, room_name, name):
            console.print(f"[red]Not found:[/red] {name}")
            raise typer.Exit(1)
    console.print(f"[green]Skill removed:[/green] {room_name}/{name}")


@doc_ref(
    usage="mycelium skill print",
    desc="Print the Mycelium agent skill (SKILL.md): how an agent takes part in a room. Save it where your agent CLI reads skills, e.g. <code>~/.claude/skills/mycelium/SKILL.md</code>.",
    group="skill",
)
@app.command(name="print")
def skill_print() -> None:
    """Print the Mycelium agent skill, to install by hand into an agent CLI.

    This is Mycelium's own SKILL.md (the protocol an agent follows in a room),
    not an entry in a room's skills store above. Agents the runner or
    the desktop app start don't need it: their notes and wake prompts carry the
    commands. It is for an agent CLI you start yourself, e.g.:

        mycelium skill print > ~/.claude/skills/mycelium/SKILL.md
    """
    rel = "skills/mycelium/SKILL.md"
    fallback_parts = ("skills", "mycelium", "SKILL.md")
    try:
        with resources.as_file(resources.files("mycelium").joinpath(rel)) as p:
            terminal.echo(p.read_text())
    except (TypeError, FileNotFoundError):
        fallback = Path(__file__).parent.parent.joinpath(*fallback_parts)
        if fallback.exists():
            terminal.echo(fallback.read_text())
        else:
            terminal.secho("SKILL.md not found", fg=typer.colors.RED)
            raise typer.Exit(1)
