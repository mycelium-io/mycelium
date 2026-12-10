# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""An agent's terminal is read on this machine and goes nowhere else.

The module that reads it imports nothing that can reach a hub, and only the
code that draws it imports that module; the session, which talks to the hub,
never does. A new import of either kind fails here by name.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

from mycelium.tui.data import panes

TUI = Path(panes.__file__).resolve().parents[1]

#: All that :mod:`mycelium.tui.data.panes` may import: none of it talks to a hub.
PANES_MAY_IMPORT = {
    "__future__",
    "dataclasses",
    "mycelium.integrations.herdr.bridge",
    "mycelium.tui.data",
}

#: Who may import the panes module: the app's layer that shows a terminal,
#: the frame and its drawing (types only), and the shots' stand-in.
MAY_IMPORT_PANES = {
    "members.py",
    "view.py",
    "render/agents.py",
    "shots/panes.py",
}

#: Modules that reach a hub: the reader of a terminal imports none of these.
HUB = (
    "httpx",
    "mycelium_backend_client",
    "mycelium.client",
    "mycelium.rooms",
    "mycelium.tui.data.session",
)


def imports(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            out |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
    return out


def test_the_terminal_reader_imports_nothing_that_reaches_a_hub() -> None:
    assert imports(Path(panes.__file__)) <= PANES_MAY_IMPORT


def test_herdrs_bridge_reaches_no_hub_either() -> None:
    from mycelium.integrations.herdr import bridge

    reached = {m for m in imports(Path(bridge.__file__)) if m.startswith(HUB)}
    assert reached == set()


def test_only_the_code_that_shows_a_terminal_imports_its_reader() -> None:
    importers = {
        str(path.relative_to(TUI))
        for path in TUI.rglob("*.py")
        if path != Path(panes.__file__) and "mycelium.tui.data.panes" in imports(path)
    }
    assert importers == MAY_IMPORT_PANES
    assert "session.py" not in str(importers)


def test_the_hub_session_never_sees_a_screen() -> None:
    assert "mycelium.tui.data.panes" not in imports(TUI / "data" / "session.py")


class Registry:
    def __init__(self, panes_: dict[str, str]) -> None:
        self.panes = panes_
        self.asked: list[tuple[str, str]] = []

    def get(self, room: str, handle: str) -> SimpleNamespace | None:
        self.asked.append((room, handle))
        pane = self.panes.get(f"{room}/{handle}")
        return SimpleNamespace(pane=pane) if pane else None


class Bridge:
    def __init__(self, text: str | None, panes_: dict[str, str]) -> None:
        self.text = text
        self.registry = Registry(panes_)
        self.read: list[str] = []

    def read_pane(self, pane: str, lines: int) -> str | None:
        self.read.append(pane)
        return self.text


def test_a_screen_is_read_from_the_registrys_pane_and_cleaned() -> None:
    bridge = Bridge("ok\x1b]52;c;c2VjcmV0\x07 done", {"acme/ada": "p1"})
    shown = panes.screen("acme", "ada", bridge=bridge)  # ty: ignore[invalid-argument-type]
    assert bridge.read == ["p1"]
    assert shown.text is not None
    assert "\x1b" not in shown.text
    assert "\x07" not in shown.text


def test_an_agent_not_on_this_machine_says_so() -> None:
    bridge = Bridge("x", {})
    assert panes.screen("acme", "ada", bridge=bridge) == panes.Screen(None, panes.NOT_HERE)  # ty: ignore[invalid-argument-type]
    assert bridge.read == []


def test_a_closed_pane_says_so() -> None:
    bridge = Bridge(None, {"acme/ada": "p1"})
    assert panes.screen("acme", "ada", bridge=bridge).why == panes.UNREAD  # ty: ignore[invalid-argument-type]


def test_a_handle_never_reaches_into_another_key() -> None:
    bridge = Bridge("x", {"acme/a/b": "p9"})
    assert not panes.here("acme", "a/b", bridge=bridge)  # ty: ignore[invalid-argument-type]
    assert panes.screen("acme", "a/b", bridge=bridge).text is None  # ty: ignore[invalid-argument-type]
    assert bridge.registry.asked == []
