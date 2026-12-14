# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Your own settings, the ones that follow you across the app, the TUI and
the CLI (``contracts/personal-settings.json``).

They live on the hub under your handle, so these commands are clients of
``/api/users/{handle}/settings``: the hub holds the table, fills in defaults
and refuses a value a setting doesn't take. Settings set on each machine
(a notification sound, desktop notifications) never reach the hub and aren't
listed.
"""

from __future__ import annotations

import json as json_module
from typing import TYPE_CHECKING, Any, NoReturn

import typer
from rich.table import Table

from mycelium import terminal
from mycelium.cli_options import acts_as, emits_json
from mycelium.client import typed_client
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref
from mycelium.error_handler import print_error
from mycelium.terminal import Console

if TYPE_CHECKING:
    from mycelium_backend_client.models import PersonalSettingsRead

app = typer.Typer(
    help="Your own settings, which follow you across the app, the TUI and the CLI.",
    no_args_is_help=True,
)
console = Console()

_TRUE = {"on", "true", "yes", "1"}
_FALSE = {"off", "false", "no", "0"}


def _read(handle: str) -> PersonalSettingsRead:
    from mycelium.client import answered
    from mycelium_backend_client.api.users import (
        get_personal_settings_api_users_handle_settings_get as get_api,
    )
    from mycelium_backend_client.models import PersonalSettingsRead

    with typed_client(MyceliumConfig.load()) as client:
        return answered(get_api.sync_detailed(handle=handle, client=client), PersonalSettingsRead)


def _change(handle: str, changes: dict[str, Any]) -> PersonalSettingsRead:
    from mycelium.client import answered
    from mycelium_backend_client.api.users import (
        patch_personal_settings_api_users_handle_settings_patch as patch_api,
    )
    from mycelium_backend_client.models import (
        PatchPersonalSettingsApiUsersHandleSettingsPatchChanges as Changes,
    )
    from mycelium_backend_client.models import PersonalSettingsRead

    with typed_client(MyceliumConfig.load()) as client:
        resp = patch_api.sync_detailed(
            handle=handle, client=client, body=Changes.from_dict(changes)
        )
        return answered(resp, PersonalSettingsRead)


def _entries(read: PersonalSettingsRead) -> list[dict[str, Any]]:
    return [s.to_dict() for s in read.settings]


def _entry(read: PersonalSettingsRead, setting_id: str) -> dict[str, Any]:
    for entry in _entries(read):
        if entry["id"] == setting_id:
            return entry
    known = ", ".join(e["id"] for e in _entries(read))
    terminal.echo(f"No setting {setting_id!r}. Settings: {known}", err=True)
    raise typer.Exit(1)


def parse_value(entry: dict[str, Any], raw: str) -> Any:
    """The value ``raw`` stands for, for a setting of ``entry``'s type. A value
    the setting doesn't take is passed on as typed, for the hub to refuse."""
    kind = entry["type"]
    if kind == "bool":
        word = raw.strip().lower()
        return True if word in _TRUE else False if word in _FALSE else raw
    if kind == "number":
        try:
            return int(raw)
        except ValueError:
            return raw
    if kind == "json":
        try:
            return json_module.loads(raw)
        except ValueError:
            return raw
    return raw


def shown(entry: dict[str, Any], value: Any) -> str:
    """A value as the terminal shows it: on/off for a bool, (empty) for no text."""
    if entry["type"] == "bool":
        return "on" if value else "off"
    if entry["type"] == "json":
        if not value:
            return "(none)"
        return f"{len(value)} changed" if isinstance(value, dict) else f"{len(value)} imported"
    if value == "":
        return "(empty)"
    return str(value)


def _fail(ctx: typer.Context, error: Exception) -> NoReturn:
    print_error(error, verbose=bool(ctx.obj and ctx.obj.get("verbose")))
    raise typer.Exit(1) from None


@doc_ref(
    usage="mycelium settings ls",
    desc="List your settings that follow you across the app, the TUI and the CLI.",
    group="config",
)
@app.command("ls")
@acts_as()
@emits_json()
def settings_ls(ctx: typer.Context, handle: str | None = None) -> None:
    """List your settings, with each one's value and whether you changed it."""
    try:
        read = _read(handle or "")
    except Exception as e:  # noqa: BLE001
        _fail(ctx, e)
    if ctx.obj and ctx.obj.get("json"):
        terminal.echo(json_module.dumps(_entries(read), indent=2))
        return
    table = Table(show_lines=False, box=None, pad_edge=False)
    table.add_column("Setting", style="cyan", no_wrap=True)
    table.add_column("Value")
    table.add_column("Applies to", style="dim")
    table.add_column("", style="dim")
    for entry in _entries(read):
        changed = entry["value"] != entry["default"]
        where = {"all": "everywhere", "app": "the app", "tui": "the TUI"}[entry["where"]]
        table.add_row(
            entry["id"],
            shown(entry, entry["value"]),
            where,
            f"default {shown(entry, entry['default'])}" if changed else "",
        )
    console.print(table)


@doc_ref(
    usage="mycelium settings get <setting>",
    desc="Print one of your settings: its value, what it does and what it takes.",
    group="config",
)
@app.command("get")
@acts_as()
@emits_json()
def settings_get(
    ctx: typer.Context,
    setting: str = typer.Argument(..., help="The setting's id, from `mycelium settings ls`."),
    handle: str | None = None,
) -> None:
    """Print one setting: its value, what it does and what it takes."""
    try:
        read = _read(handle or "")
    except Exception as e:  # noqa: BLE001
        _fail(ctx, e)
    entry = _entry(read, setting)
    if ctx.obj and ctx.obj.get("json"):
        terminal.echo(json_module.dumps(entry, indent=2))
        return
    console.print(f"[cyan]{entry['id']}[/cyan]  {shown(entry, entry['value'])}")
    console.print(f"  {entry['label']}. {entry['description']}")
    takes = {
        "bool": "on or off",
        "choice": ", ".join(entry.get("choices") or []),
        "text": "text",
        "number": "a whole number",
        "json": "JSON: "
        + {
            "list-of-objects": "a list of objects",
            "map-of-string-lists": "an object mapping each name to a list of strings",
        }.get(entry.get("shape") or "", "a value"),
    }[entry["type"]]
    console.print(f"  [dim]Takes {takes}; default {shown(entry, entry['default'])}.[/dim]")


@doc_ref(
    usage="mycelium settings set <setting> <value> | --reset",
    desc="Change one of your settings, or put it back to its default with --reset.",
    group="config",
)
@app.command("set")
@acts_as()
@emits_json()
def settings_set(
    ctx: typer.Context,
    setting: str = typer.Argument(..., help="The setting's id, from `mycelium settings ls`."),
    value: str | None = typer.Argument(None, help="Its new value: on/off for a switch."),
    reset: bool = typer.Option(False, "--reset", help="Put the setting back to its default."),
    handle: str | None = None,
) -> None:
    """Change one setting (on/off for a switch), or put it back with --reset."""
    if (value is None) == (not reset):
        terminal.echo("Give a value, or --reset to put the setting back to its default.", err=True)
        raise typer.Exit(2)
    who = handle or ""
    try:
        entry = _entry(_read(who), setting)
        new = None if reset else parse_value(entry, value or "")
        read = _change(who, {setting: new})
    except typer.Exit:
        raise
    except Exception as e:  # noqa: BLE001
        _fail(ctx, e)
    entry = _entry(read, setting)
    if ctx.obj and ctx.obj.get("json"):
        terminal.echo(json_module.dumps(entry, indent=2))
        return
    console.print(f"[cyan]{entry['id']}[/cyan]  {shown(entry, entry['value'])}")
