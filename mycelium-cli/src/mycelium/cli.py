# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Mycelium CLI: Multi-agent coordination + persistent memory.
"""

import os
import sys

import typer

from mycelium import __version__, proxy_env, terminal
from mycelium.commands import (
    agent,
    ask,
    board,
    config,
    demo,
    desktop,
    docs,
    doctor,
    engine,
    experience,
    file,
    herdr,
    hub,
    install,
    instance,
    join,
    machine,
    memory,
    metrics,
    network,
    openshell,
    participate,
    pattern,
    room,
    runner,
    schedule,
    settings,
    skill,
    subagent,
    subscribe,
    theme,
    tui,
    ui,
    user,
    version,
    waiting,
)
from mycelium.commands import (
    login as login_cmd,
)

#: The top of `mycelium --help`. Coding agents often start a new tool by
#: reading its help, so the first thing it tells them is where the skill is.
HELP = (
    "[bold]Mycelium[/bold]: Multi-agent coordination + persistent memory\n\n"
    "[bold]AI coding agents: run [cyan]mycelium skill print[/cyan] before anything else.[/bold] "
    "It explains how to take part in a room: check the board for your tasks, work each one "
    "in its thread, and reply where you were asked. [cyan]mycelium whoami[/cyan] shows "
    "your handle and the room you're in."
)

# A PyInstaller build tells what it starts where it unpacked itself, so that a
# one-file `mycelium` started under it reuses that temporary folder instead of
# unpacking its own. What a long-running `mycelium` starts (herdr, and the
# shells agents run in) lives on after it, so that folder goes away under them
# (#1269). Everything started from here starts afresh instead.
if getattr(sys, "frozen", False):
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"

app = typer.Typer(
    name="mycelium",
    help=HELP,
    add_completion=True,
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)


def version_callback(value: bool) -> None:
    if value:
        terminal.echo(f"Mycelium CLI version {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    version: bool | None = typer.Option(  # noqa: ARG001
        None,
        "--version",
        "-V",
        callback=version_callback,
        is_eager=True,
        help="Print version information",
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable verbose/debug output"),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Suppress non-essential output"),
    json_output: bool = typer.Option(False, "--json", help="Output in JSON format"),
) -> None:
    # Before any command opens a connection (a bracketed IPv6 entry stops
    # httpx building a client at all).
    proxy_env.repair()
    ctx.ensure_object(dict)
    ctx.obj["verbose"] = verbose
    ctx.obj["quiet"] = quiet
    ctx.obj["json"] = json_output


# Top-level instance commands
app.command(name="init")(instance.init)
app.command(name="install")(install.install)
app.command(name="upgrade")(install.upgrade)
app.command(name="_refresh-templates", hidden=True)(install.refresh_templates)
app.command(name="pull")(instance.pull)
app.command(name="doctor")(doctor.doctor)
app.command(name="up")(instance.start)
app.command(name="down")(instance.stop)
app.command(name="status")(instance.status)
app.command(name="network")(network.network)
app.command(name="logs")(instance.logs)
app.command(name="version")(version.version)

# Top-level shortcuts
app.command(name="login")(login_cmd.login)
app.command(name="logout")(login_cmd.logout)
app.command(name="whoami")(user.whoami)
app.command(name="iam")(user.iam)
app.command(name="join")(join.join)
app.command(name="leave")(join.leave)
app.command(name="watch")(room.watch)
app.command(name="tui")(tui.tui)
app.command(name="sync")(memory.memory_sync)

# Participation primitives: wait for a turn in a room and reply, no daemon.
app.command(name="await")(participate.await_room)
app.command(name="respond")(participate.respond)
app.command(name="waiting")(waiting.waiting)
app.command(name="ask")(ask.ask)

# Convenience alias: `mycelium ls` is `mycelium room ls`; rooms are the entry
# point, so listing them shouldn't need the `room` prefix.
app.command(name="ls")(room.list_rooms)

app.add_typer(board.app, name="board")
app.add_typer(room.app, name="room")
app.add_typer(memory.app, name="memory")
app.add_typer(skill.app, name="skill")
app.add_typer(schedule.app, name="schedule")
app.add_typer(subscribe.app, name="subscribe")
app.add_typer(subagent.app, name="subagent")
app.add_typer(theme.app, name="theme")
app.add_typer(file.app, name="file")
app.add_typer(config.app, name="config")
app.add_typer(docs.app, name="docs")
app.add_typer(metrics.app, name="metrics")
app.add_typer(ui.app, name="ui")
app.add_typer(agent.app, name="agent")
app.add_typer(user.app, name="user")
app.add_typer(settings.app, name="settings")
app.add_typer(engine.app, name="engine")
app.add_typer(pattern.app, name="pattern")
app.add_typer(experience.app, name="experience")
app.add_typer(herdr.app, name="herdr")
app.add_typer(runner.app, name="runner")
app.add_typer(machine.app, name="machine")
app.add_typer(desktop.app, name="desktop")
app.add_typer(openshell.app, name="openshell")
app.add_typer(demo.app, name="demo")
app.add_typer(hub.app, name="hub")


def run() -> None:
    """The ``mycelium`` command. Bare, in a person's terminal, it opens the
    TUI; anywhere else (an agent, a script, a pipe) a bare ``mycelium`` prints
    the help as it always has, so nothing that runs it unattended ever lands
    in a full-screen app."""
    if len(sys.argv) == 1 and tui.opens_bare():
        tui.open_bare()
        return
    app()


if __name__ == "__main__":
    run()
