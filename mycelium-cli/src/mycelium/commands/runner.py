# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium runner``: let the app start agents on this machine.

Run it once and leave it running. It looks for the agent CLIs installed here,
tells the hub what it found, and starts agents in herdr when someone asks for
one from the app. It only ever dials out to
the hub, so it works the same against a hub on this laptop or one elsewhere.

The app can only start what the scan found, in folders you allowed with
``--root`` (default: the folder you run it from).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from mycelium.cli_options import emits_json
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref

app = typer.Typer(
    help="Let the app start agents on this machine: scan for agent CLIs, take launches.",
    invoke_without_command=True,
)
console = Console()


def _log_path() -> Path:
    """What the runner did (``mycelium.runner.log``), however it was started."""
    from mycelium.runner.daemon import runner_dir

    return runner_dir() / "runner.log"


def _out_path() -> Path:
    """A detached runner's terminal output: its banner, and a crash's traceback.

    Kept apart from ``runner.log``, which the runner rotates.
    """
    from mycelium.runner.daemon import runner_dir

    return runner_dir() / "runner.out"


def running_pid() -> int | None:
    """The pid of this machine's runner, when one is running, the desktop app's included."""
    from mycelium.runner.daemon import registered

    found = registered()
    return found[0] if found else None


def runs_in_app() -> bool:
    """Whether this machine's runner is the one inside the desktop app."""
    from mycelium.runner.daemon import APP, registered

    found = registered()
    return found is not None and found[1] == APP


def _signed_out_hub() -> str | None:
    """The hub that refused the running runner's sign-in, from what it last
    wrote about itself; ``None`` when it's connected or says nothing."""
    from mycelium.runner.daemon import read_sync

    hub = (read_sync() or {}).get("hub")
    if not isinstance(hub, dict) or not hub.get("signed_out"):
        return None
    url = hub.get("url")
    return url if isinstance(url, str) and url else MyceliumConfig.load().server.api_url


def _scan_table(found: list, *, herdr: bool) -> Table:
    table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
    table.add_column("Agent CLI")
    table.add_column("Version")
    table.add_column("Can start", justify="center")
    table.add_column("Note", style="dim")
    for f in found:
        if not f.installed:
            continue
        table.add_row(
            f.name, f.version or "", "[green]yes[/]" if f.launchable else "no", f.note or ""
        )
    if not any(f.installed for f in found):
        table.add_row("[dim]none found[/]", "", "", "")
    if not herdr:
        table.caption = "herdr isn't running here, so nothing can be started. https://herdr.dev"
    return table


@doc_ref(
    usage="mycelium runner [--root <folder>]... [--detach]",
    desc="Let the app start agents on this machine: scan for agent CLIs, take launches from the hub.",
    group="agent",
)
@app.callback()
def runner(
    ctx: typer.Context,
    root: list[Path] = typer.Option(
        None,
        "--root",
        help="A folder agents may be started in (repeatable; default: this folder)",
    ),
    detach: bool = typer.Option(False, "--detach", "-d", help="Run in the background"),
    trust_hub: bool = typer.Option(
        False,
        "--trust-hub",
        help="Start agents the hub asks for without asking here. Only for a hub nobody "
        "else can reach: anyone who can reach the hub could start agents on this machine.",
    ),
) -> None:
    """Connect this machine to the hub so the app can start agents on it.

    Each agent the app asks for waits until you say yes here, with
    `mycelium runner approve <id>`, since anyone who can reach the hub can ask.
    A device paired with `mycelium runner pair` skips the question, within
    what the pairing allows.

    Examples:
        mycelium runner
        mycelium runner --root ~/code --detach
        mycelium runner requests
        mycelium runner approve 3f9a12c4b0de
    """
    if ctx.invoked_subcommand is not None:
        return
    from mycelium.runner.daemon import Runner

    roots = [p.expanduser().resolve() for p in (root or [Path.cwd()])]
    if (pid := running_pid()) is not None and pid != os.getpid():
        in_app = runs_in_app()
        whose = "the Mycelium app's" if in_app else "one"
        console.print(
            f"[yellow]A runner is already running here[/yellow]: {whose} (pid {pid}). "
            "One machine runs one runner. See it with: mycelium runner status"
        )
        # The usual reason someone runs this with one already going: the
        # machine isn't showing up, because the hub refused its sign-in.
        if (signed_out := _signed_out_hub()) is not None:
            from mycelium.runner.daemon import signed_out_message

            restart = "quit and reopen Mycelium" if in_app else "restart that runner"
            console.print(f"It isn't connected: {signed_out_message(signed_out)} Then {restart}.")
        raise typer.Exit(1)

    if detach:
        args = [sys.argv[0], "runner", *(a for r in roots for a in ("--root", str(r)))]
        if trust_hub:
            args.append("--trust-hub")
        with _out_path().open("ab") as out:
            proc = subprocess.Popen(  # noqa: S603 - this same CLI, code-built arguments
                args,
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        console.print(
            f"[green]Runner started[/green] in the background (pid {proc.pid}). "
            f"Log: {_log_path()}\nStop it with: mycelium runner stop"
        )
        return

    config = MyceliumConfig.load()
    daemon = Runner(config, roots=roots, trust_hub=trust_hub)

    def _terminate(*_: object) -> None:
        daemon.stop()
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _terminate)
    found = daemon.scan()
    console.print(f"[bold]{daemon.label}[/bold] · runner [cyan]{daemon.id}[/cyan]")
    # Say which host it uses, so `config set runner.host` visibly took effect.
    where = getattr(daemon.host, "url", None)
    console.print(
        f"[dim]Starts agents in[/dim] {daemon.host.name}"
        + (f" [dim]at {where}[/dim]" if where else "")
        + ("" if daemon.herdr else " [yellow](not running)[/yellow]")
    )
    console.print(_scan_table(found, herdr=daemon.herdr))
    console.print(f"[dim]Agents may be started in: {', '.join(str(r) for r in daemon.roots)}[/dim]")
    console.print(
        f"[dim]In the app's Machines page, add this machine with its code "
        f"[/dim][cyan]{daemon.id}[/cyan][dim] to start agents here.[/dim]"
    )
    if trust_hub:
        console.print("[yellow]Starting what the hub asks for without asking here.[/yellow]")
    else:
        console.print("[dim]Each start waits for your yes here. Ctrl-C to disconnect.[/dim]\n")
    try:
        daemon.run()
    except KeyboardInterrupt:
        daemon.stop()
        daemon.goodbye()
        console.print("\n[dim]Disconnected. Agents already started keep running in herdr.[/dim]")


def _say_hub_refused(e: Exception, state: dict, local: dict | None, *, as_json: bool) -> None:
    """Say what the hub answered when asked about this runner, instead of a reading."""
    status = getattr(e, "status_code", None)
    if status == 404:  # noqa: PLR2004
        # The hub answers 404 for a runner it never heard from, and for one
        # the caller doesn't own (it shows a runner only to its owner).
        said = "The hub has no runner by that id that this terminal's credential can see."
        if local is None:
            said = "The hub hasn't heard from it."
        if as_json:
            state["hub_note"] = said
            typer.echo(json.dumps(state, indent=2, default=str))
            return
        console.print(f"[dim]{escape(said)}[/dim]")
        return
    # What the hub answered, not a reading of it: a refusal or a proxy's
    # error page says nothing about whether the runner is connected.
    # Asked from an agent's pane, a 401 is the pane's credential, not the
    # runner's, so it points at whoami rather than at signing in.
    said = f"The hub answered {status}, so this can't say whether the runner is connected."
    if status == 401:  # noqa: PLR2004
        said += (
            " It refused the credential this terminal uses."
            " Run `mycelium whoami --sources` to see which credential that is."
        )
    if as_json:
        state["hub_error"] = said
        typer.echo(json.dumps(state, indent=2, default=str))
    else:
        console.print(f"[yellow]{escape(said)}[/yellow]")
    raise typer.Exit(1)


@doc_ref(
    usage="mycelium runner status [--hub]",
    desc="Show whether this machine's runner is running and connected to the hub.",
    group="agent",
)
@app.command("status")
@emits_json("as_json")
def runner_status(
    as_json: bool = False,
    hub: bool = typer.Option(False, "--hub", help="Also ask the hub what it sees of this runner."),
) -> None:
    """Whether this machine's runner is running, and whether its heartbeats get
    through, its last sync pass and any error, as the runner itself wrote them.

    The runner is what sends the heartbeats, so its word is the answer. The
    hub is asked only with ``--hub``, or when no running runner has written
    anything here.
    """
    import httpx

    from mycelium import runners
    from mycelium.client import typed_client
    from mycelium.exceptions import HubError
    from mycelium.runner.daemon import read_sync, runner_id

    pid = running_pid()
    rid = runner_id()
    local = _local_facts(read_sync()) if pid else None
    state: dict = {
        "runner": rid,
        "running": pid is not None,
        "pid": pid,
        "local": local,
        "hub": None,
    }
    if not as_json:
        console.print(
            f"runner [cyan]{rid}[/cyan]: " + (f"running (pid {pid})" if pid else "not running")
        )
        for line in _local_lines(local):
            console.print(f"  {line}")
    if local is not None and not hub:
        if as_json:
            typer.echo(json.dumps(state, indent=2, default=str))
        return
    try:
        with typed_client(
            MyceliumConfig.load(), timeout=5, raise_on_unexpected_status=False
        ) as client:
            seen = runners.read(client, rid)
    except HubError as e:
        _say_hub_refused(e, state, local, as_json=as_json)
        return
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
        # Not reached, or reached something that didn't answer as the hub does
        # (a proxy's page on a status the route declares).
        reached = not isinstance(e, httpx.HTTPError)
        said = "the hub's answer couldn't be read" if reached else f"hub unreachable: {e}"
        if as_json:
            state["hub_error"] = said if reached else str(e)
            typer.echo(json.dumps(state, indent=2, default=str))
        else:
            console.print(f"[yellow]{escape(said)}[/yellow]")
        raise typer.Exit(1) from None
    if as_json:
        state["hub"] = seen.to_dict()
        typer.echo(json.dumps(state, indent=2, default=str))
        return
    connected = "[green]connected[/]" if seen.connected else "[yellow]not connected[/]"
    console.print(f"hub: {connected} · herdr {'yes' if seen.herdr else 'no'}")
    for a in seen.agents or []:
        console.print(f"  @{a.handle} in {a.room} · {a.framework} · {a.status}")


def _local_facts(sync: dict | None) -> dict | None:
    """What the running runner last wrote about itself (``read_sync``), or ``None``."""
    if sync is None:
        return None
    hub = sync.get("hub") or {}
    return {
        "connected": hub.get("connected"),
        "signed_out": hub.get("signed_out"),
        "last_heartbeat_at": hub.get("last_heartbeat_at"),
        "last_pass_at": sync.get("last_pass_at"),
        "last_pass_ms": sync.get("last_pass_ms"),
        "sync_error": sync.get("error"),
    }


def _ago(at: str | None) -> str | None:
    from datetime import UTC, datetime

    if not at:
        return None
    try:
        seconds = (datetime.now(UTC) - datetime.fromisoformat(at)).total_seconds()
    except ValueError:
        return None
    return f"{max(0, round(seconds))}s ago" if seconds < 120 else f"{round(seconds / 60)}m ago"


def _local_lines(local: dict | None) -> list[str]:
    """The runner's own facts, one per line, for ``runner status``."""
    if local is None:
        return []
    beat = _ago(local.get("last_heartbeat_at"))
    if local.get("connected"):
        hub = "[green]connected[/] to the hub" + (f", last heartbeat {beat}" if beat else "")
    elif local.get("signed_out"):
        hub = "[yellow]not connected[/]: the hub refused this computer's sign-in"
    else:
        hub = "[yellow]not connected[/] to the hub" + (
            f" (last heartbeat that got through: {beat})" if beat else ""
        )
    lines = [hub]
    ran = _ago(local.get("last_pass_at"))
    if ran:
        took = local.get("last_pass_ms")
        lines.append(f"last sync pass {ran}" + (f", took {took}ms" if took is not None else ""))
    if local.get("sync_error"):
        lines.append(f"[yellow]sync error:[/yellow] {escape(str(local['sync_error']))}")
    return lines


@doc_ref(
    usage="mycelium runner requests",
    desc="List what the hub asked this machine to start that is waiting for your yes.",
    group="agent",
)
@app.command("requests")
def runner_requests() -> None:
    """What is waiting for your yes: agents the hub asked this machine to start."""
    from mycelium.runner import approvals

    waiting = approvals.pending()
    if not waiting:
        console.print("[dim]Nothing is waiting.[/dim]")
        return
    for request in waiting:
        console.print(f"[bold]{request.get('title')}[/bold]  [cyan]{request.get('id')}[/cyan]")
        console.print(f"{request.get('message')}\n")
    console.print("[dim]Answer with: mycelium runner approve <id> / decline <id>[/dim]")


def _answer(job_id: str, *, yes: bool) -> None:
    from mycelium.runner import approvals

    try:
        request = approvals.answer(job_id, yes=yes)
    except approvals.ApprovalError as e:
        console.print(f"[red]{e}[/red] See what is: mycelium runner requests")
        raise typer.Exit(1) from None
    said = "[green]Starting[/green]" if yes else "[yellow]Declined[/yellow]"
    console.print(f"{said}: {request.get('title')}")


@doc_ref(
    usage="mycelium runner approve <id>",
    desc="Say yes to an agent the hub asked this machine to start.",
    group="agent",
)
@app.command("approve")
def runner_approve(job_id: str = typer.Argument(..., help="The request's id")) -> None:
    """Start an agent the hub asked for (see `mycelium runner requests`)."""
    _answer(job_id, yes=True)


@doc_ref(
    usage="mycelium runner decline <id>",
    desc="Say no to an agent the hub asked this machine to start.",
    group="agent",
)
@app.command("decline")
def runner_decline(job_id: str = typer.Argument(..., help="The request's id")) -> None:
    """Refuse an agent the hub asked for; the app is told it was declined."""
    _answer(job_id, yes=False)


@doc_ref(
    usage=(
        "mycelium runner pair [--hub <url>] [--name <name>] [--folder <folder>]... "
        "[--cli <id>]... [--days <n>]"
    ),
    desc="Pair this machine with your hub, so it connects there and its agents start without approval.",
    group="agent",
)
@app.command("pair")
def runner_pair(
    hub: str | None = typer.Option(
        None,
        "--hub",
        help="The desktop app's hub to join, e.g. http://10.8.0.2:3718. Pairing is how "
        "another machine connects to it.",
    ),
    name: str | None = typer.Option(
        None, "--name", help="What the hub calls this machine (default: its host name)"
    ),
    folder: list[Path] = typer.Option(
        None,
        "--folder",
        help="A folder agents can start in (repeatable; default: all runner folders)",
    ),
    cli: list[str] = typer.Option(
        None, "--cli", help="An agent CLI it can start, by id (repeatable; default: any)"
    ),
    days: int = typer.Option(
        90, "--days", min=0, help="Days until the pairing expires (0: no expiry)"
    ),
) -> None:
    """Print a code to pair this machine with your computer.

    Type the code in the app on your computer (Machines, Add machine, Pair).
    Launches and restarts the app asks for then start here without approval,
    within the folders, agent CLIs and duration you set here. Everything else
    still needs approval. Run it on this machine, with the runner running.

    With --hub, the same code also joins this machine to that hub: the desktop
    app's hub answers another machine only once it's paired. The hub signs
    this machine a token, the runner moves there, and every request from this
    machine to that hub carries the token. `mycelium runner unpair --hub`
    leaves it.

    Examples:
        mycelium runner pair --hub http://10.8.0.2:3718
        mycelium runner pair
        mycelium runner pair --folder ~/code --cli opencode --days 30
    """
    import socket
    import time

    from mycelium.runner import pairing

    hub = hub.rstrip("/") if hub else None
    if hub and not hub.startswith(("http://", "https://")):
        console.print("[red]--hub is the hub's address, like http://10.8.0.2:3718[/red]")
        raise typer.Exit(2)
    machine = name or socket.gethostname().split(".")[0]

    if running_pid() is None:
        console.print(
            "[yellow]The runner isn't running.[/yellow] Pairing needs it: "
            "start it with `mycelium runner --detach`, then try again."
        )
        raise typer.Exit(1)
    limits = pairing.Limits.make(folders=folder, clis=cli, days=days)
    code = pairing.offer(limits)
    covers = ", ".join(limits.folders) or "all runner folders"
    clis = ", ".join(limits.clis) or "any agent CLI"
    ends = f"expires in {days} days" if days else "no expiry"
    console.print(
        f"\nPairing code: [bold cyan]{pairing.show_code(code)}[/bold cyan]\n\n"
        "On your computer, open the Machines page, click Add machine → Pair, "
        "and enter this code.\n"
        f"[dim]Limits: {covers}; {clis}; {ends}. "
        f"The code can be used once and expires in "
        f"{int(pairing.OFFER_TTL.total_seconds() // 60)} minutes.[/dim]\n"
    )
    deadline = time.monotonic() + pairing.OFFER_TTL.total_seconds()
    joined = hub is None
    knock_at = 0.0
    said = ""
    try:
        with console.status("Waiting for your computer to pair…") as status:
            while time.monotonic() < deadline:
                if not joined and time.monotonic() >= knock_at:
                    knock_at = time.monotonic() + pairing.KNOCK_EVERY_S
                    got = pairing.knock(str(hub), code, machine)
                    if isinstance(got, pairing.PairedHub):
                        pairing.save_paired_hub(got)
                        joined = True
                        console.print(
                            f"[green]Joined[/green] {hub} as '{got.name}'. {_runner_moves()}"
                        )
                        status.update("Finishing the pairing on your computer…")
                    elif got != said:
                        # Until the code is typed there, the hub says none is waiting.
                        said = got
                        status.update(
                            "Waiting for the code to be typed on your computer…"
                            if got.startswith("No code")
                            else f"Waiting for your computer: {got}"
                        )
                if joined and (made := pairing.landed(code)) is not None:
                    console.print(
                        f"[green]Paired[/green] with '{made.name}', key "
                        f"[cyan]{pairing.fingerprint(made.key)}[/cyan]. Check that your computer shows the same key."
                        f"\n[dim]To remove it: mycelium runner unpair '{made.name}'[/dim]"
                    )
                    return
                if code[: pairing.OFFER_ID_LEN] not in pairing.live_offers():
                    break
                time.sleep(0.5)
    except KeyboardInterrupt:
        pairing.withdraw(code)
        console.print("[dim]Cancelled. The code no longer works.[/dim]")
        raise typer.Exit(1) from None
    pairing.withdraw(code)
    console.print(
        "[yellow]The code expired or had too many wrong attempts. Run this again for a new one.[/yellow]"
    )
    raise typer.Exit(1)


@doc_ref(
    usage="mycelium runner pairings",
    desc="List paired computers, their limits and when they expire.",
    group="agent",
)
@app.command("pairings")
@emits_json("as_json")
def runner_pairings(as_json: bool = False) -> None:
    """List paired computers, their limits and when they expire."""
    from mycelium.runner import pairing

    found = pairing.load()
    if as_json:
        out = [{**p.wire(), "expired": p.expired()} for p in found]
        typer.echo(json.dumps(out, indent=2))
        return
    if not found:
        console.print("[dim]No paired computers. Pair one with: mycelium runner pair[/dim]")
        return
    table = Table(show_header=True, header_style="bold", box=None, pad_edge=False)
    for col in ("Computer", "Key", "Folders", "Agent CLIs", "Expires"):
        table.add_column(col)
    for p in found:
        ends = p.limits.expires_at[:10] if p.limits.expires_at else "never"
        table.add_row(
            p.name,
            pairing.fingerprint(p.key),
            "\n".join(p.limits.folders) or "[dim]all runner folders[/dim]",
            ", ".join(p.limits.clis) or "[dim]any[/dim]",
            f"[red]ended {ends}[/red]" if p.expired() else ends,
        )
    console.print(table)


def _env_of(pid: int) -> dict[str, str] | None:
    """A process's environment, where this system shows it (``/proc``); ``None`` elsewhere."""
    try:
        raw = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return None
    pairs = (item.split(b"=", 1) for item in raw.split(b"\0") if b"=" in item)
    return {k.decode(errors="replace"): v.decode(errors="replace") for k, v in pairs}


def _runner_moves() -> str:
    """What happens to the runner here once this machine has paired: it moves
    to the paired hub at its next heartbeat, unless its environment names a
    hub, which wins (``caller.paired_hub``)."""
    pid = running_pid()
    env = _env_of(pid) if pid is not None else None
    named = (env if env is not None else os.environ).get("MYCELIUM_API_URL")
    if pid is None:
        return "Start the runner here (mycelium runner --detach), and it connects there."
    if named:
        return (
            f"The runner here has MYCELIUM_API_URL set ({named}), so it stays on that hub "
            "until it's started without it."
        )
    return "The runner moves there at its next heartbeat."


def _leave_hub() -> None:
    """Tell the hub this machine joined to drop it, then forget its token."""
    import httpx

    from mycelium.runner import pairing

    paired = pairing.paired_hub()
    if paired is None:
        console.print("[dim]This machine hasn't joined a hub by pairing.[/dim]")
        return
    headers = {pairing.MACHINE_HEADER: paired.token}
    try:
        resp = httpx.delete(f"{paired.hub}/api/pairing/self", headers=headers, timeout=10.0)
        told = resp.status_code in (204, 403)  # 403: it had already dropped this machine
    except httpx.HTTPError:
        told = False
    pairing.forget_paired_hub()
    if told:
        console.print(f"[green]Left[/green] {paired.hub}. It no longer answers this machine.")
    else:
        console.print(
            f"[yellow]Forgot[/yellow] {paired.hub}, but couldn't reach it to say so. "
            f"Remove '{paired.name}' under [[hub.paired_machines]] in that computer's config.toml."
        )


@doc_ref(
    usage="mycelium runner unpair <name> | --hub",
    desc="Remove a pairing, or leave the hub this machine joined by pairing.",
    group="agent",
)
@app.command("unpair")
def runner_unpair(
    name: str | None = typer.Argument(None, help="The paired computer's name, or its key id"),
    hub: bool = typer.Option(
        False, "--hub", help="Leave the hub this machine joined with `runner pair --hub`"
    ),
) -> None:
    """Remove a pairing. It takes effect immediately.

    With --hub, this machine leaves the hub it joined: the hub drops it and its
    token, and nothing from this machine reaches that hub until it pairs again.
    """
    from mycelium.runner import pairing

    if hub:
        _leave_hub()
        return
    if not name:
        console.print("[red]Name the paired computer, or use --hub to leave the hub.[/red]")
        raise typer.Exit(2)
    try:
        gone = pairing.remove(name)
    except pairing.PairingError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from None
    console.print(f"[green]Unpaired[/green] '{gone.name}'. Its requests need approval again.")


@doc_ref(
    usage="mycelium runner stop",
    desc="Stop this machine's background runner. Agents it started keep running in herdr.",
    group="agent",
)
@app.command("stop")
def runner_stop() -> None:
    """Stop the runner. Agents it started keep running in herdr."""
    pid = running_pid()
    if pid is None:
        console.print("[dim]No runner is running here.[/dim]")
        return
    if runs_in_app():
        # Its pid is the app's supervisor: signalling it would stop the hub and
        # everything else the app runs.
        console.print("The runner here is the Mycelium app's. Quit the app to stop it.")
        raise typer.Exit(1)
    os.kill(pid, signal.SIGTERM)
    console.print(f"[green]Stopped[/green] the runner (pid {pid}).")


@doc_ref(
    usage="mycelium runner scan",
    desc="List the agent CLIs on this machine and which of them herdr can start.",
    group="agent",
)
@app.command("scan")
@emits_json("json_out")
def runner_scan(json_out: bool = False) -> None:
    """What the runner would report: the agent CLIs here, and which herdr can start."""
    from mycelium.integrations.herdr import HerdrBridge
    from mycelium.runner import frameworks

    bridge = HerdrBridge()
    herdr = bridge.available()
    found = frameworks.scan(bridge.supported_kinds() if herdr else None)
    if json_out:
        print(json.dumps({"herdr": herdr, "frameworks": [f.wire() for f in found]}))
        return
    console.print(_scan_table(found, herdr=herdr))
