# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium desktop``: run Mycelium on this machine without Docker.

What the desktop app runs underneath its window, and the same thing from a
terminal. ``serve --mode hub`` runs a hub here (API, UI) plus the
runner; ``serve --mode client --hub-url <url>`` runs only the runner, for a
hub elsewhere.
"""

from __future__ import annotations

import json
import os
import signal
import stat
import sys
import threading
from pathlib import Path
from typing import Any, cast

import typer

from mycelium.cli_options import confirms
from mycelium.doc_ref import doc_ref
from mycelium.terminal import Console

app = typer.Typer(help="Run Mycelium on this machine without Docker (what the desktop app runs).")
console = Console(stderr=True)

_MARK = {"running": "[green]●[/]", "starting": "[yellow]◐[/]", "failed": "[red]✗[/]"}


def _log_line(event: dict[str, Any]) -> str:
    """One event as a line of the log file."""
    import time

    stamp = time.strftime("%H:%M:%S")
    kind = event.get("type")
    if kind == "log":
        return f"{stamp} {event['component']:>6} | {event['line']}"
    if kind == "error":
        return f"{stamp} {event['component']:>6} ! {event['message']}"
    if kind == "warning":
        return f"{stamp}   warn ! {event['message']}"
    if kind != "status":
        return f"{stamp} {json.dumps(event)}"
    states = ", ".join(
        f"{name} {c['state']}" + (f" ({c['detail']})" if c.get("detail") else "")
        for name, c in event.get("components", {}).items()
        if c["state"] != "disabled"
    )
    return f"{stamp} status - {states}"


def _human(event: dict[str, Any]) -> None:
    kind = event.get("type")
    if kind == "status":
        parts = []
        for name, c in event["components"].items():
            if c["state"] == "disabled":
                continue
            mark = _MARK.get(c["state"], "[dim]○[/]")
            detail = f" [dim]{c['detail']}[/]" if c.get("detail") else ""
            parts.append(f"{mark} {name}{detail}")
        console.print("  ".join(parts) + f"   [dim]{event['ui_url']}[/]")
    elif kind == "error":
        console.print(f"[red]{event['component']}:[/] {event['message']}")
    elif kind == "warning":
        console.print(f"[yellow]![/] {event['message']}")


@doc_ref(
    usage="mycelium desktop serve --mode hub|client [--hub-url <url>] [--root <folder>]... [--json]",
    desc="Run a hub on this machine without Docker, or only the runner for a hub elsewhere.",
    group="agent",
)
@app.command("serve")
def serve(
    mode: str = typer.Option(
        "hub", "--mode", help="hub: run a hub here. client: join one elsewhere"
    ),
    hub_url: str | None = typer.Option(None, "--hub-url", help="With --mode client: the hub's URL"),
    root: list[Path] = typer.Option(
        None, "--root", help="A folder agents may be started in (repeatable; default: your home)"
    ),
    json_out: bool = typer.Option(
        False, "--json", help="Status, logs and errors as JSON lines on stdout (for the app)"
    ),
    share_usage: bool | None = typer.Option(
        None,
        "--share-usage/--no-share-usage",
        help="Send the hub's anonymous usage stats (default: config.toml's telemetry setting)",
    ),
    voice: bool | None = typer.Option(
        None,
        "--voice/--no-voice",
        help="Let the hub transcribe the mic (default: config.toml's voice.enabled)",
    ),
    voice_model: str | None = typer.Option(
        None,
        "--voice-model",
        help="The speech model, fast or accurate (default: config.toml's voice.model)",
    ),
    ui_token_stdin: bool = typer.Option(
        False,
        "--ui-token-stdin",
        hidden=True,
        help="Read the app's launch token from the first line of stdin (the app passes it)",
    ),
) -> None:
    """Run Mycelium here and keep it running until stopped.

    Examples:
        mycelium desktop serve
        mycelium desktop serve --mode client --hub-url https://hub.example.com
    """
    from mycelium.desktop.supervisor import Mode, Supervisor

    if mode not in ("hub", "client"):
        console.print("[red]--mode is hub or client.[/]")
        raise typer.Exit(2)
    if mode == "client" and not hub_url:
        console.print("[red]--mode client needs --hub-url.[/]")
        raise typer.Exit(2)
    if voice_model not in (None, "fast", "accurate"):
        console.print("[red]--voice-model is fast or accurate.[/]")
        raise typer.Exit(2)

    from mycelium.desktop.events import EventWriter
    from mycelium.desktop.supervisor import LOG_PATH

    # One log per run: what every part said, and each change of state. It's
    # written from a thread of its own, so a slow disk or an app that stops
    # reading never holds up the threads draining each program's output.
    writer = EventWriter(LOG_PATH, line=_log_line, stdout=sys.stdout if json_out else None)

    def emit(event: dict[str, Any]) -> None:
        writer.emit(event)
        if not json_out and event.get("type") != "log":
            _human(event)

    from mycelium.old_daemon import remove_old_daemon

    for unit in remove_old_daemon():
        emit({"type": "log", "component": "app", "line": f"removed the old daemon's job {unit}"})

    roots = [p.expanduser().resolve() for p in (root or [Path.home()])]
    # The app's token for this launch arrives on stdin, never in an environment,
    # which any program running as this user can read (`ps eww`, /proc).
    ui_token = sys.stdin.readline().strip() or None if ui_token_stdin else None
    sup = Supervisor(
        cast("Mode", mode),
        hub_url=hub_url,
        roots=roots,
        emit=emit,
        share_usage=share_usage,
        voice=voice,
        voice_model=voice_model,
        ui_token=ui_token,
    )

    def _stop(*_: object) -> None:
        sup.stop()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    if json_out and stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode):
        # The app holds a pipe to our stdin; when it goes away, so do we.
        def watch_parent() -> None:
            for _ in sys.stdin:
                pass
            sup.stop()

        threading.Thread(target=watch_parent, daemon=True).start()
    try:
        sup.run()
    finally:
        writer.close()


def model_view(llm: Any) -> dict[str, Any]:
    """The model settings as the app shows them. The key itself never leaves:
    only whether one is saved and its last four characters, to recognise it by."""
    key = (llm.api_key or "").strip()
    return {
        "model": llm.model or None,
        "base_url": llm.base_url or None,
        "has_key": bool(key),
        "key_hint": key[-4:] if len(key) >= 8 else None,
    }


def apply_model(llm: Any, body: dict[str, Any]) -> None:
    """Write ``body`` onto ``llm``. A field that is absent stays as it is; an
    empty one clears it. So the app can change the model without resending a
    key it was never shown."""
    if "model" in body:
        model = str(body["model"] or "").strip()
        if model and "/" not in model.strip("/"):
            msg = f"{model!r} isn't provider/model, like anthropic/claude-sonnet-4-6"
            raise ValueError(msg)
        llm.model = model or None
    if "api_key" in body:
        llm.api_key = str(body["api_key"] or "").strip() or None
    if "base_url" in body:
        llm.base_url = str(body["base_url"] or "").strip() or None


@doc_ref(
    usage="mycelium desktop model [--set]",
    desc="The model the hub on this machine runs its agents with, as JSON. With --set, reads new settings as JSON on stdin.",
    group="agent",
)
@app.command("model")
def model(
    set_: bool = typer.Option(
        False,
        "--set",
        help='Read {"model", "api_key", "base_url"} as JSON on stdin and save them',
    ),
) -> None:
    """The model settings (``llm.*`` in config.toml) the hub's own agents use.

    What the desktop app's settings read and write. The key is read from stdin
    rather than taken as an argument, so it never shows in the process list.
    A field left out of the JSON keeps its saved value; an empty one clears it.

    Examples:
        mycelium desktop model
        echo '{"model": "anthropic/claude-sonnet-4-6", "api_key": "sk-ant-..."}' | mycelium desktop model --set
    """
    from mycelium.config import MyceliumConfig

    config = MyceliumConfig.load()
    if set_:
        try:
            body = json.loads(sys.stdin.read() or "{}")
        except json.JSONDecodeError:
            console.print("[red]--set reads a JSON object on stdin.[/]")
            raise typer.Exit(2) from None
        if not isinstance(body, dict):
            console.print("[red]--set reads a JSON object on stdin.[/]")
            raise typer.Exit(2)
        try:
            apply_model(config.llm, body)
        except ValueError as exc:
            console.print(f"[red]{exc}[/]")
            raise typer.Exit(2) from None
        config.save()
    sys.stdout.write(json.dumps(model_view(config.llm)) + "\n")


@doc_ref(
    usage="mycelium desktop link <scheme> <address>",
    desc="Save where a scheme's references open, as a [links] entry in config.toml.",
    group="agent",
)
@app.command("link")
def link(
    scheme: str = typer.Argument(..., help="The scheme, a lowercase word like geumul"),
    address: str = typer.Argument(..., help="An http or https address with {id} where the id goes"),
) -> None:
    """Save ``scheme = address`` under ``[links]`` in config.toml.

    What the desktop app runs when someone uses the address a message's
    context brought for a scheme they had no link for. The entry is checked
    the way the app reads ``[links]``, so one it would leave out isn't saved.

    Examples:
        mycelium desktop link geumul "https://geumul.example/scene/{id}"
    """
    from mycelium.config import MyceliumConfig
    from mycelium.desktop.links import problem

    why = problem(scheme, address)
    if why:
        console.print(f"[red]{scheme}: {why}[/]")
        raise typer.Exit(2)
    config = MyceliumConfig.load()
    links = dict(config.links) if isinstance(config.links, dict) else {}
    links[scheme] = address
    config.links = links
    config.save()
    sys.stdout.write(json.dumps({"scheme": scheme, "address": address}) + "\n")


@doc_ref(
    usage="mycelium desktop restart-herdr [--yes]",
    desc="Restart herdr's server when it's from before Mycelium was updated, so its terminals can read protected folders again.",
    group="agent",
)
@app.command("restart-herdr")
@confirms()
def restart_herdr(yes: bool = False) -> None:
    """Restart herdr's server when it's still the one from before an update.

    After Mycelium is updated in place, the herdr server that kept running is
    from the old version, and macOS can refuse it and its terminals access to
    folders like ~/Documents. Restarting it stops the agents running in it;
    this says what happens to them and asks first.

    Examples:
        mycelium desktop restart-herdr
        mycelium desktop restart-herdr --yes
    """
    from mycelium.desktop import herdr_server
    from mycelium.desktop.supervisor import STALE_HERDR_WARNING, Locator

    server = herdr_server.stale(Locator().app_herdr())
    if server is None:
        console.print("The app's herdr server is current; there's nothing to restart.")
        return
    console.print(STALE_HERDR_WARNING)
    console.print(herdr_server.agents_after_restart())
    if not yes and not typer.confirm("Restart herdr's server now?", default=False):
        raise typer.Exit(1)
    try:
        herdr_server.restart(server)
    except herdr_server.RestartError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(1) from None
    console.print("[green]✓[/] herdr's server restarted.")


@doc_ref(
    usage="mycelium desktop experiences [--add ID PATH] [--remove ID]",
    desc="The experiences on this machine, as JSON. --add adds one's content from a .zip or folder; --remove takes it off.",
    group="agent",
)
@app.command("experiences")
def experiences(
    add: tuple[str, Path] | None = typer.Option(
        None, "--add", help="An experience's id and the .zip or folder its content comes in"
    ),
    remove: str | None = typer.Option(None, "--remove", help="Take an experience off this machine"),
) -> None:
    """Ready-made rooms to explore, added from a file: what the desktop app's
    Experiences section reads and writes.

    Adding one points the hub at its content (``patterns.dir``, personas only);
    the hub reads it the next time it starts.

    Examples:
        mycelium desktop experiences
        mycelium desktop experiences --add patterns-explorer ~/Downloads/patterns.zip
        mycelium desktop experiences --remove patterns-explorer
    """
    from mycelium.config import MyceliumConfig
    from mycelium.desktop import experiences as xp

    config = MyceliumConfig.load()
    try:
        if add is not None:
            xp.add(config, add[0], add[1])
            config.save()
        elif remove is not None:
            xp.remove(config, remove)
            config.save()
    except xp.ExperienceError as exc:
        console.print(f"[red]{exc}[/]")
        raise typer.Exit(2) from None
    sys.stdout.write(json.dumps(xp.view(config)) + "\n")
