# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""This machine's UI settings, shared by the app and the TUI.

They live in ``~/.mycelium/config.toml`` under ``[ui]``, one table per group of
ids (``composer.auto-pair`` is ``auto-pair`` under ``[ui.composer]``). Only what
differs from a setting's default is written, and a stored value its type
refuses reads as the default, so a hand edit can't put a wrong value in front
of a UI. Nothing here reaches the hub.

The table is a copy of ``contracts/personal-settings.json``;
``tests/test_ui_settings.py`` asserts it against the file. The app's server
(``/api/ui-settings``) and the TUI read the same file with the same rules.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig

TEXT_MAX = 200
JSON_MAX = 65536

#: Every UI setting, in the contract's order.
SETTINGS: list[dict[str, Any]] = [
    {
        "id": "general.send",
        "label": "Send with",
        "description": "Which key sends a message; the other one starts a new line.",
        "type": "choice",
        "choices": ["enter", "mod-enter"],
        "default": "enter",
        "where": "all",
        "group": "General",
    },
    {
        "id": "general.long-paste",
        "label": "Attach long pastes",
        "description": (
            "A paste longer than this many characters is attached as a text file instead. "
            "0 never does."
        ),
        "type": "number",
        "min": 0,
        "default": 10000,
        "where": "all",
        "group": "General",
    },
    {
        "id": "general.agent-avatars",
        "label": "Agent avatars",
        "description": (
            "Show agents as their creature or their initials. People always show their initials."
        ),
        "type": "choice",
        "choices": ["creatures", "initials"],
        "default": "creatures",
        "where": "app",
        "group": "General",
    },
    {
        "id": "general.time-zone",
        "label": "Time zone",
        "description": "The zone days and times are shown in. Empty means this computer's.",
        "type": "text",
        "default": "",
        "where": "all",
        "group": "General",
    },
    {
        "id": "composer.auto-pair",
        "label": "Close brackets and quotes",
        "description": (
            "Typing an opening bracket, quote or tag adds its closing one, "
            "with the cursor in between."
        ),
        "type": "bool",
        "default": True,
        "where": "all",
        "group": "Composer",
    },
    {
        "id": "code.wrap",
        "label": "Wrap code",
        "description": (
            "Code blocks wrap long lines instead of scrolling sideways. "
            "Each block also has a button to flip it."
        ),
        "type": "bool",
        "default": True,
        "where": "all",
        "group": "Appearance",
    },
    {
        "id": "keys.overrides",
        "label": "Keyboard shortcuts",
        "description": (
            "The app's shortcuts changed from their defaults, by action id. "
            "The TUI's keys are its own."
        ),
        "type": "json",
        "shape": "map-of-string-lists",
        "default": {},
        "where": "app",
        "group": "Keyboard",
    },
    {
        "id": "notifications.scope",
        "label": "Notify me about",
        "description": "Only what needs you, or everything in your rooms.",
        "type": "choice",
        "choices": ["needs-me", "everything"],
        "default": "needs-me",
        "where": "app",
        "group": "Notifications",
    },
    {
        "id": "notifications.sound",
        "label": "Play a sound",
        "description": "Ring when a notification arrives.",
        "type": "bool",
        "default": True,
        "where": "app",
        "group": "Notifications",
    },
    {
        "id": "notifications.desktop",
        "label": "Desktop notifications",
        "description": "Show notifications from the operating system.",
        "type": "bool",
        "default": False,
        "where": "app",
        "group": "Notifications",
    },
]

BY_ID: dict[str, dict[str, Any]] = {s["id"]: s for s in SETTINGS}

_TRUE = {"on", "true", "yes", "1"}
_FALSE = {"off", "false", "no", "0"}


class SettingRefused(ValueError):
    """A value the table refuses, with the sentence that says why."""


def _split(setting_id: str) -> tuple[str, str]:
    table, _, name = setting_id.partition(".")
    return table, name


def takes(spec: dict[str, Any]) -> str:
    """What a setting takes, in words."""
    kind = spec["type"]
    if kind == "bool":
        return "on or off"
    if kind == "choice":
        return "one of " + ", ".join(spec["choices"])
    if kind == "text":
        return f"text of at most {TEXT_MAX} characters"
    if kind == "number":
        low, high = spec.get("min"), spec.get("max")
        if low is not None and high is not None:
            return f"a whole number from {low} to {high}"
        if low is not None:
            return f"a whole number of at least {low}"
        if high is not None:
            return f"a whole number of at most {high}"
        return "a whole number"
    return "JSON: an object mapping each name to a list of strings"


def _fits(spec: dict[str, Any], value: Any) -> bool:
    kind = spec["type"]
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "choice":
        return isinstance(value, str) and value in spec["choices"]
    if kind == "text":
        return isinstance(value, str) and len(value) <= TEXT_MAX
    if kind == "number":
        low, high = spec.get("min"), spec.get("max")
        return (
            isinstance(value, int)
            and not isinstance(value, bool)
            and (low is None or value >= low)
            and (high is None or value <= high)
        )
    return (
        isinstance(value, dict)
        and all(isinstance(v, list) and all(isinstance(s, str) for s in v) for v in value.values())
        and len(json.dumps(value)) <= JSON_MAX
    )


def refusal(setting_id: str, value: Any) -> str | None:
    """Why ``value`` can't be stored for ``setting_id``, or None when it can."""
    spec = BY_ID.get(setting_id)
    if spec is None:
        return f"{setting_id} is not a UI setting. See `mycelium config ui`."
    if _fits(spec, value):
        return None
    shown = json.dumps(value)
    if len(shown) > 80:  # noqa: PLR2004
        shown = shown[:77] + "..."
    return f"ui.{setting_id} takes {takes(spec)}, not {shown}"


def parse(setting_id: str, raw: str) -> Any:
    """The value ``raw`` stands for, typed in a terminal, for that setting. A
    value the setting doesn't take is returned as typed, for :func:`write` to
    refuse with its reason."""
    kind = BY_ID[setting_id]["type"] if setting_id in BY_ID else "text"
    if kind == "bool":
        word = raw.strip().lower()
        return True if word in _TRUE else False if word in _FALSE else raw
    if kind in ("number", "json"):
        try:
            return json.loads(raw)
        except ValueError:
            return raw
    return raw


def read(config: MyceliumConfig) -> dict[str, Any]:
    """Every UI setting's value, its default where nothing valid is stored."""
    out: dict[str, Any] = {}
    for spec in SETTINGS:
        table, name = _split(spec["id"])
        stored = (getattr(config.ui, table) or {}).get(name, spec["default"])
        out[spec["id"]] = stored if _fits(spec, stored) else spec["default"]
    return out


def write(config: MyceliumConfig, setting_id: str, value: Any) -> None:
    """Set one setting on ``config`` (``None`` puts it back to its default),
    leaving the save to the caller. Raises :class:`SettingRefused`."""
    if setting_id not in BY_ID or value is not None:
        why = refusal(setting_id, value)
        if why:
            raise SettingRefused(why)
    table, name = _split(setting_id)
    own = dict(getattr(config.ui, table) or {})
    if value is None or value == BY_ID[setting_id]["default"]:
        own.pop(name, None)
    else:
        own[name] = value
    setattr(config.ui, table, own or None)


def shown(setting_id: str, value: Any) -> str:
    """A value as the terminal shows it."""
    kind = BY_ID[setting_id]["type"]
    if kind == "bool":
        return "on" if value else "off"
    if kind == "json":
        return f"{len(value)} changed" if value else "(none)"
    if value == "":
        return "(empty)"
    return str(value)
