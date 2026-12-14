# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Config commands for Mycelium CLI."""

import json as json_module
import subprocess
import sys
from pathlib import Path

import typer
from rich.table import Table

from mycelium import terminal, ui_settings
from mycelium.cli_options import emits_json
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref
from mycelium.error_handler import print_error

app = typer.Typer(
    help="View and update Mycelium settings. Global config lives at ~/.mycelium/config.toml.",
    no_args_is_help=True,
)

ENVIRONMENTS = {
    "local": {
        "api_url": "http://localhost:8000",
    },
}


def _ui_id(key: str) -> bool:
    """Whether ``key`` names a UI setting (``ui.<group>.<name>``) rather than a
    plain ``[ui]`` field like ``ui.public_host``."""
    return key.startswith("ui.") and key.count(".") >= 2  # noqa: PLR2004


def _set_ui(key: str, value: str | None, *, reset: bool) -> None:
    """``config set ui.<id>``: checked against the UI settings' table."""
    setting = key.removeprefix("ui.")
    if (value is None) == (not reset):
        terminal.secho(
            "Error: Give a value, or --reset to put the setting back to its default.",
            fg=typer.colors.RED,
        )
        raise typer.Exit(2)
    config = MyceliumConfig.load()
    new = None if reset else ui_settings.parse(setting, value or "")
    ui_settings.write(config, setting, new)
    config.save()
    now = ui_settings.read(config)[setting]
    terminal.secho(f"Set {key} = {ui_settings.shown(setting, now)}", fg=typer.colors.GREEN)


@doc_ref(
    usage="mycelium config show",
    desc="Print current configuration (API URL, identity, active room).",
    group="config",
)
@app.command("show")
@emits_json()
def show(ctx: typer.Context) -> None:
    """Show current configuration."""
    try:
        json_output = ctx.obj.get("json", False) if ctx.obj else False
        config = MyceliumConfig.load()

        if json_output:
            terminal.echo(
                json_module.dumps(
                    config.model_dump(mode="json", exclude_none=True),
                    indent=2,
                )
            )
        else:
            terminal.secho("Current configuration:", bold=True)
            terminal.echo(f"  API URL:      {config.server.api_url}")
            if config.identity.name:
                terminal.echo(f"  Identity:     {config.identity.name}")
            if config.rooms.active:
                terminal.echo(f"  Active Room:  {config.rooms.active}")
            if config.llm.model:
                terminal.echo(f"  LLM Model:    {config.llm.model}")
            if config.llm.base_url:
                terminal.echo(f"  LLM Base URL: {config.llm.base_url}")
            if config.llm.api_key:
                masked = config.llm.api_key[:8] + "..." if len(config.llm.api_key) > 8 else "***"
                terminal.echo(f"  LLM API Key:  {masked}")
            terminal.echo(f"  Backend Port: {config.runtime.backend_port}")

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)
        raise typer.Exit(1) from None


@doc_ref(
    usage="mycelium config set <key> <value> [--env <preset>]",
    desc="Set a configuration value or switch environment preset.",
    group="config",
)
@app.command("set")
def set_config(
    ctx: typer.Context,
    key: str = typer.Argument(None, help="Config key (e.g., server.api_url)"),
    value: str = typer.Argument(
        None, help="Config value, or - to read it from stdin (empty clears it)"
    ),
    env: str = typer.Option(None, "--env", "-e", help="Apply environment preset (local)"),
    reset: bool = typer.Option(
        False, "--reset", help="Put a UI setting (ui.<id>) back to its default."
    ),
) -> None:
    """
    Set a configuration value or switch environment.

    Examples:
        mycelium config set server.api_url http://myhost:8000
        mycelium config set ui.composer.auto-pair off
        mycelium config set ui.code.wrap --reset
        mycelium config set --env local
    """
    try:
        if key and _ui_id(key):
            _set_ui(key, value, reset=reset)
            return
        if reset:
            terminal.secho("Error: --reset is for UI settings (ui.<id>)", fg=typer.colors.RED)
            raise typer.Exit(1)
        if env:
            if env not in ENVIRONMENTS:
                terminal.secho(
                    f"Error: Unknown environment '{env}'. Valid: {', '.join(ENVIRONMENTS.keys())}",
                    fg=typer.colors.RED,
                )
                raise typer.Exit(1)
            env_vals = ENVIRONMENTS[env]
            config = MyceliumConfig.load()
            config.server.api_url = env_vals["api_url"]
            config.save()
            terminal.secho(f"Switched to {env}", fg=typer.colors.GREEN)
            return

        if not key or not value:
            terminal.secho("Error: Provide key and value, or use --env", fg=typer.colors.RED)
            raise typer.Exit(1)

        # `-` reads the value from stdin, so a key never shows in the process
        # list; an empty one there clears the setting (the hub's Hub page).
        from_stdin = value == "-"
        if from_stdin:
            value = sys.stdin.read().strip()

        config = MyceliumConfig.load()
        parts = key.split(".")

        # Try to coerce JSON arrays/bools/numbers so list fields round-trip correctly
        parsed_value: object = value if value or not from_stdin else None
        try:
            parsed_value = json_module.loads(value)
        except (json_module.JSONDecodeError, ValueError):
            pass

        if len(parts) == 2:
            section = getattr(config, parts[0])
            setattr(section, parts[1], parsed_value)
        elif len(parts) == 1:
            setattr(config, parts[0], parsed_value)
        else:
            raise ValueError(f"Unsupported key format: {key}")

        config.save()
        terminal.secho(
            # A value from stdin may be a key, so it isn't echoed.
            f"Set {key}"
            if from_stdin
            else f"Set {key} = {value[:20]}{'...' if len(value) > 20 else ''}",
            fg=typer.colors.GREEN,
        )

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)
        raise typer.Exit(1) from None


@doc_ref(
    usage="mycelium config ui",
    desc="List this machine's UI settings, shared by the app and the TUI, with their values.",
    group="config",
)
@app.command("ui")
@emits_json()
def ui_config(ctx: typer.Context) -> None:
    """List the UI settings the app and the TUI share, with each one's value.

    Change one with `mycelium config set ui.<setting> <value>`.
    """
    try:
        values = ui_settings.read(MyceliumConfig.load())
    except Exception as e:  # noqa: BLE001
        print_error(e, verbose=bool(ctx.obj and ctx.obj.get("verbose")))
        raise typer.Exit(1) from None
    if ctx.obj and ctx.obj.get("json", False):
        entries = [{**s, "value": values[s["id"]]} for s in ui_settings.SETTINGS]
        terminal.echo(json_module.dumps(entries, indent=2))
        return
    table = Table(show_lines=False, box=None, pad_edge=False)
    table.add_column("Setting", style="cyan", no_wrap=True)
    table.add_column("Value")
    table.add_column("Applies to", style="dim")
    table.add_column("", style="dim")
    where = {"all": "the app and the TUI", "app": "the app", "tui": "the TUI"}
    for spec in ui_settings.SETTINGS:
        sid, value = spec["id"], values[spec["id"]]
        changed = value != spec["default"]
        table.add_row(
            f"ui.{sid}",
            ui_settings.shown(sid, value),
            where[spec["where"]],
            f"default {ui_settings.shown(sid, spec['default'])}" if changed else "",
        )
    terminal.Console().print(table)


@doc_ref(
    usage="mycelium config get <key>",
    desc="Read a configuration value.",
    group="config",
)
@app.command("get")
@emits_json()
def get_config(
    ctx: typer.Context,
    key: str = typer.Argument(..., help="Config key (e.g., server.api_url)"),
) -> None:
    """Get a configuration value."""
    try:
        config = MyceliumConfig.load()
        if _ui_id(key):
            setting = key.removeprefix("ui.")
            if setting not in ui_settings.BY_ID:
                raise ui_settings.SettingRefused(ui_settings.refusal(setting, None) or "")
            ui_value = ui_settings.read(config)[setting]
            if ctx.obj and ctx.obj.get("json", False):
                terminal.echo(json_module.dumps({"key": key, "value": ui_value}, indent=2))
            else:
                terminal.echo(ui_settings.shown(setting, ui_value))
            return
        parts = key.split(".")
        value = config
        for part in parts:
            value = getattr(value, part)

        if value is None:
            print_error(f"Config key '{key}' not found")
            raise typer.Exit(1)

        if ctx.obj and ctx.obj.get("json", False):
            if hasattr(value, "model_dump"):
                value = value.model_dump(mode="json")
            terminal.echo(json_module.dumps({"key": key, "value": value}, indent=2, default=str))
        else:
            terminal.echo(value)

    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)
        raise typer.Exit(1) from None


@doc_ref(
    usage="mycelium config apply [--restart] [--migrate-env]",
    desc="Regenerate .env from config.toml and optionally restart containers.",
    group="config",
)
@app.command("apply")
def apply_config(
    ctx: typer.Context,
    restart: bool = typer.Option(
        False, "--restart", "-r", help="Restart Docker containers after applying"
    ),
    migrate_env: bool = typer.Option(
        False,
        "--migrate-env",
        help="Import LLM and runtime settings from the existing .env into config.toml before generating",
    ),
) -> None:
    """
    Regenerate ~/.mycelium/.env from config.toml.

    config.toml is the single source of truth. This command derives the
    Docker .env file from it so that ``docker compose`` picks up any
    changes you made via ``mycelium config set``.

    For installs that predate the unified config, use --migrate-env to
    import LLM keys, ports, and CFN settings from the existing .env into
    config.toml first.  This is safe to run multiple times.

    Examples:
        mycelium config apply                  # regenerate .env
        mycelium config apply --migrate-env    # import .env → config.toml, then regenerate
        mycelium config apply --restart        # regenerate .env and restart containers
    """
    try:
        config = MyceliumConfig.load()

        if migrate_env:
            _migrate_env_to_config(config)

        from mycelium.docker_utils import write_env_file

        env_path = write_env_file(config)
        terminal.secho(f"  ✓ Wrote {env_path}", fg=typer.colors.GREEN)

        if restart:
            terminal.echo("  Restarting containers...")
            restart_containers(env_path)

    except typer.Exit:
        raise
    except Exception as e:
        verbose = ctx.obj.get("verbose", False) if ctx.obj else False
        print_error(e, verbose=verbose)
        raise typer.Exit(1) from None


def restart_containers(env_path: Path, services: list[str] | None = None) -> None:
    """Recreate the Docker stack's containers (or just ``services``) with ``env_path``.

    Raises ``typer.Exit(1)`` when compose can't be found or the restart fails.
    """
    compose_path = _find_compose_path()
    if not compose_path:
        terminal.secho("  ✗ Could not find compose.yml", fg=typer.colors.RED)
        raise typer.Exit(1)

    from mycelium.docker_utils import read_build_mode

    cmd = [
        "docker",
        "compose",
        "-p",
        "mycelium",
        "-f",
        str(compose_path),
    ]

    # When the stack was started with `mycelium up --build`, inject
    # compose-dev.yml so `pull_policy: never` stays in effect and the
    # restart uses the locally-built images instead of pulling from GHCR.
    restart_env: dict[str, str] | None = None
    if read_build_mode(env_path) == "dev":
        dev_compose = Path(__file__).parent.parent / "docker" / "compose-dev.yml"
        if dev_compose.exists():
            cmd += ["-f", str(dev_compose)]
            # MYCELIUM_REPO_ROOT is referenced by compose-dev.yml build
            # contexts; it isn't used during a plain recreate (no --build),
            # but compose still needs it resolvable for var substitution.
            import os

            repo_root = dev_compose.parent.parent.parent.parent.parent
            restart_env = {**os.environ, "MYCELIUM_REPO_ROOT": str(repo_root)}

    cmd += [
        "--env-file",
        str(env_path),
        "up",
        "--force-recreate",
        "-d",
        *(services or []),
    ]
    result = subprocess.run(cmd, text=True, env=restart_env, check=False)
    if result.returncode == 0:
        terminal.secho("  ✓ Containers restarted", fg=typer.colors.GREEN)
    else:
        terminal.secho("  ✗ Restart failed", fg=typer.colors.RED)
        raise typer.Exit(1)


def _find_compose_path() -> Path | None:
    """Find the compose file: same logic as install.py but simplified."""
    import importlib.resources

    bundled = Path.home() / ".mycelium" / "docker" / "compose.yml"
    if bundled.exists():
        return bundled

    cwd_candidate = Path.cwd() / "services" / "docker-compose.yml"
    if cwd_candidate.exists():
        return cwd_candidate

    try:
        pkg_path = Path(str(importlib.resources.files("mycelium")))
        for depth in range(2, 7):
            candidate = pkg_path.parents[depth] / "services" / "docker-compose.yml"
            if candidate.exists():
                return candidate
    except Exception:
        pass

    try:
        ref = importlib.resources.files("mycelium.docker") / "compose.yml"
        dest = Path.home() / ".mycelium" / "docker" / "compose.yml"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(ref.read_bytes())
        return dest
    except Exception:
        return None


# ── .env → config.toml migration ─────────────────────────────────────────


def _parse_env_file(env_path: Path) -> dict[str, str]:
    """Read a .env file into a dict, skipping comments and blank lines."""
    vals: dict[str, str] = {}
    if not env_path.exists():
        return vals
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        vals[key.strip()] = value.strip()
    return vals


def _migrate_env_to_config(config: "MyceliumConfig") -> None:
    """Import LLM and runtime settings from the existing .env into config.

    Only fills in fields that are empty/default in config.toml, never
    overwrites values the user already set in TOML.
    """
    env_path = config.get_global_config_dir() / ".env"
    env = _parse_env_file(env_path)
    if not env:
        terminal.secho("  ⚠ No .env found to migrate", fg=typer.colors.YELLOW)
        return

    changed = False

    if not config.llm.model and env.get("LLM_MODEL"):
        config.llm.model = env["LLM_MODEL"]
        changed = True
    if not config.llm.api_key and env.get("LLM_API_KEY"):
        config.llm.api_key = env["LLM_API_KEY"]
        changed = True
    base_url = env.get("LLM_BASE_URL", "").strip()
    if not config.llm.base_url and base_url:
        config.llm.base_url = base_url
        changed = True

    env_backend_port = env.get("MYCELIUM_BACKEND_PORT")
    if env_backend_port and config.runtime.backend_port == 8000:  # still default
        try:
            config.runtime.backend_port = int(env_backend_port)
            changed = True
        except ValueError:
            pass
    env_frontend_port = env.get("MYCELIUM_UI_PORT")
    if env_frontend_port and config.runtime.frontend_port == 3000:  # still default
        try:
            config.runtime.frontend_port = int(env_frontend_port)
            changed = True
        except ValueError:
            pass

    if not config.runtime.data_dir and env.get("MYCELIUM_DATA_DIR"):
        config.runtime.data_dir = env["MYCELIUM_DATA_DIR"]
        changed = True

    if changed:
        config.save()
        terminal.secho("  ✓ Migrated .env settings into config.toml", fg=typer.colors.GREEN)
    else:
        terminal.echo("  ℹ config.toml already has all settings, nothing to migrate")
