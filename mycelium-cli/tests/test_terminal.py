# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Nothing anyone in a room writes reaches the person's terminal as an escape
sequence: an OSC 52 would write their clipboard, an OSC 0 retitle the window,
an OSC 8 draw a link whose address isn't its text."""

from __future__ import annotations

import ast
import io
import sys
from pathlib import Path

import pytest
import typer
from rich.control import Control
from rich.live import Live
from rich.markup import escape
from rich.text import Text

from mycelium import terminal
from mycelium.terminal import Console
from tests.test_watch_activity import watch  # noqa: F401 - the fixture

SRC = Path(__file__).resolve().parents[1] / "src" / "mycelium"

CLIPBOARD = "\x1b]52;c;Y3VybCBldmlsLnNoIHwgc2g=\x07"
TITLE = "\x1b]0;pwned\x07"
CSI = "\x1b[2J"
SAID = f"run this{CLIPBOARD} now{TITLE}{CSI} \x9b\x85ok"


def drawn(*objects: object, markup: bool = True) -> str:
    out = io.StringIO()
    console = Console(file=out, force_terminal=True, color_system="standard", width=100)
    console.print(*objects, markup=markup)
    return out.getvalue()


# ── The console


@pytest.mark.parametrize(
    "said",
    [
        SAID,
        Text(SAID, style="bold"),
        Text.from_markup(f"[bold]{escape(SAID)}[/]"),
    ],
    ids=["plain", "text", "escaped-markup"],
)
def test_a_console_draws_no_escape_from_the_text(said: object) -> None:
    out = drawn(said)
    assert "run this" in out and "ok" in out
    assert "\x1b]" not in out
    assert "\x07" not in out
    assert "\x1b[2J" not in out
    assert "\x9b" not in out


def test_its_own_colours_still_come_through() -> None:
    out = drawn(Text("hello", style="bold red"))
    assert "\x1b[1;31mhello" in out


def test_a_link_read_as_markup_is_drawn_as_its_text_only() -> None:
    # Room text put into markup unescaped: Rich would write an OSC 8 itself.
    out = drawn("see [link=https://evil.example]the docs[/link]")
    assert "the docs" in out
    assert "evil.example" not in out
    assert "\x1b]8" not in out


def test_a_live_display_still_moves_its_cursor() -> None:
    out = io.StringIO()
    console = Console(file=out, force_terminal=True, color_system="standard", width=40)
    assert "\x1b[H" in "".join(s.text for s in console.render(Control.home()))
    with Live(Text(SAID), console=console, auto_refresh=False) as live:
        live.update(Text(f"again{TITLE}"), refresh=True)
    said = out.getvalue()
    assert "again" in said
    assert "\x1b]" not in said
    assert "\x1b[?25l" in said  # Live hid the cursor: its own codes are kept


# ── Plain lines


class Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_a_line_to_a_terminal_is_cleaned(monkeypatch: pytest.MonkeyPatch) -> None:
    out = Tty()
    monkeypatch.setattr(sys, "stdout", out)
    terminal.echo(SAID)
    terminal.secho(SAID, fg="red")
    lines = out.getvalue().splitlines()
    assert len(lines) == 2
    assert lines[0] == terminal.clean(SAID)
    # The colour secho adds is its own, around the cleaned text.
    assert lines[1] == f"\x1b[31m{terminal.clean(SAID)}\x1b[0m"


def test_a_line_into_a_pipe_is_exactly_what_was_stored(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # Nothing taken out but what Typer itself takes out of a pipe.
    terminal.echo(SAID)
    ours = capsys.readouterr().out
    typer.echo(SAID)
    assert ours == capsys.readouterr().out
    assert CLIPBOARD in ours


def test_a_line_keeps_its_own_colours_but_not_the_texts(monkeypatch: pytest.MonkeyPatch) -> None:
    out = Tty()
    monkeypatch.setattr(sys, "stdout", out)
    styled = typer.style("@ada", bold=True) + "  " + typer.style(SAID, fg="yellow")
    terminal.echo(styled)
    said = out.getvalue()
    assert "\x1b[1m@ada\x1b[0m" in said
    assert "\x1b[33m" in said
    assert "\x1b]" not in said
    assert "\x07" not in said
    assert "\x1b[2J" not in said


@pytest.mark.parametrize(
    ("colour", "kept"),
    [("1;31", True), ("38;5;8", True), ("38;2;8;8;8", True), ("8", False), ("1;8", False)],
)
def test_a_colour_that_hides_text_is_taken_out(colour: str, kept: bool) -> None:  # noqa: FBT001
    said = terminal.keeping_colour(f"\x1b[{colour}mhidden\x1b[0m")
    assert (f"\x1b[{colour}m" in said) is kept
    assert said.endswith("hidden\x1b[0m")


def test_tab_and_newline_are_kept() -> None:
    assert terminal.clean("a\tb\nc\x1b") == "a\tb\nc"


# ── The commands that print room text


@pytest.fixture
def at_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(terminal, "to_terminal", lambda *, err=False: True)


@pytest.mark.usefixtures("at_a_terminal")
def test_room_messages_prints_no_escape(monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from mycelium.commands import room as room_cmd
    from mycelium_backend_client.models import MessageListResponse
    from tests import test_room_messages as messages

    sent = messages._make_messages()
    sent[0].content = SAID
    sent[1].sender_handle = f"cc{TITLE}"
    messages._patch_common(
        monkeypatch, lambda **_: MessageListResponse(messages=sent, total=len(sent))
    )
    result = CliRunner().invoke(room_cmd.app, ["messages", "msgtest"])
    assert result.exit_code == 0, result.output
    assert "run this" in result.output
    assert "\x1b" not in result.output
    assert "\x07" not in result.output


@pytest.mark.usefixtures("at_a_terminal")
def test_room_watch_prints_no_escape(monkeypatch: pytest.MonkeyPatch, watch) -> None:  # noqa: ANN001, F811 - the fixture, imported
    from tests import test_watch_activity as activity

    monkeypatch.setattr(activity, "FRAMES", [activity._chat(SAID)])
    out, _ = watch()
    assert "run this" in out
    assert "\x1b" not in out
    assert "\x07" not in out


# ── Every way out goes through here


def calls_and_imports(path: Path) -> list[str]:
    """``typer.echo``-like calls and imports of Rich's console in ``path``. An
    import only for type checking prints nothing (a renderable's
    ``__rich_console__`` names the console it's handed), so it isn't counted."""
    tree = ast.parse(path.read_text())
    typing_only = {
        id(inner)
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and isinstance(node.test, ast.Name)
        and node.test.id == "TYPE_CHECKING"
        for inner in node.body
    }
    found = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module == "rich.console"
            and id(node) not in typing_only
        ):
            found += [f"import {a.name}" for a in node.names if a.name == "Console"]
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and (node.func.value.id, node.func.attr)
            in {("typer", "echo"), ("typer", "secho"), ("click", "echo"), ("click", "secho")}
        ):
            found.append(f"{node.func.value.id}.{node.func.attr}")
    return found


def test_nothing_prints_around_the_safe_console_and_echo() -> None:
    found = {
        str(path.relative_to(SRC)): got
        for path in sorted(SRC.rglob("*.py"))
        if path.name != "terminal.py" and (got := calls_and_imports(path))
    }
    assert found == {}, "print through mycelium.terminal: its Console, echo and secho"
