# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A person's own settings, the ones that follow them across the app, the TUI
and the CLI.

One JSON file per handle at ``preferences/<handle>/settings.json``, beside
their room folders (``room_folders.py``). Only what differs from a setting's
default is stored, so a setting nobody changed follows its default if the
default changes. Settings whose ``where`` is ``device`` stay on each machine
and never reach the hub.

The table is a copy of ``contracts/personal-settings.json``; the CLI reads it
from the hub, and ``tests/test_personal_settings.py`` asserts it against the
file.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

from app.schemas import HANDLE_PATTERN
from app.services.agent_registry import norm_handle
from app.services.filesystem import UnsafePathError, contained, get_data_dir

logger = logging.getLogger(__name__)

FILENAME = "settings.json"
TEXT_MAX = 200

#: Every personal setting, in the contract's order.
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
        "id": "appearance.theme",
        "label": "Theme",
        "description": "system, light, dark, or an installed theme's id.",
        "type": "text",
        "default": "system",
        "where": "app",
        "group": "Appearance",
    },
    {
        "id": "appearance.custom-themes",
        "label": "Imported themes",
        "description": "Themes imported as JSON.",
        "type": "json",
        "shape": "list-of-objects",
        "default": [],
        "where": "app",
        "group": "Appearance",
    },
    {
        "id": "appearance.custom-theme",
        "label": "Imported theme in use",
        "description": "Which imported theme is shown. Empty when none is.",
        "type": "text",
        "default": "",
        "where": "app",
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
        "description": (
            "Ring when a notification arrives. Set on each machine, since speakers differ."
        ),
        "type": "bool",
        "default": True,
        "where": "device",
        "group": "Notifications",
    },
    {
        "id": "notifications.desktop",
        "label": "Desktop notifications",
        "description": (
            "Show notifications from the operating system. "
            "Set on each machine, since it needs that machine's permission."
        ),
        "type": "bool",
        "default": False,
        "where": "device",
        "group": "Notifications",
    },
]

JSON_MAX = 65536

#: The settings the hub stores, by id.
STORED: dict[str, dict[str, Any]] = {s["id"]: s for s in SETTINGS if s["where"] != "device"}

_lock = threading.Lock()


class SettingRefused(ValueError):
    """A change the table refuses, with the sentence that says why."""


def _key(handle: str) -> str | None:
    key = norm_handle(handle)
    return key if key and re.fullmatch(HANDLE_PATTERN, key) else None


def _path(key: str) -> Path:
    return contained(get_data_dir() / "preferences", key) / FILENAME


def _fits_shape(shape: str, value: Any) -> tuple[bool, str]:
    """Whether a ``json`` value has its setting's shape and fits ``JSON_MAX``,
    and what the setting takes, for the refusal."""
    if shape == "list-of-objects":
        takes = "a list of objects"
        ok = isinstance(value, list) and all(isinstance(v, dict) for v in value)
    else:
        takes = "an object mapping each name to a list of strings"
        ok = isinstance(value, dict) and all(
            isinstance(v, list) and all(isinstance(s, str) for s in v) for v in value.values()
        )
    if ok and len(json.dumps(value)) > JSON_MAX:
        return False, f"{takes} of at most {JSON_MAX} bytes as JSON"
    return ok, takes


def refusal(setting_id: str, value: Any) -> str | None:
    """Why ``value`` can't be stored for ``setting_id``, or None when it can."""
    spec = STORED.get(setting_id)
    if spec is None:
        if any(s["id"] == setting_id for s in SETTINGS):
            return f"{setting_id} is set on each machine, not on the hub"
        return f"{setting_id} is not a personal setting"
    kind = spec["type"]
    if kind == "bool":
        ok = isinstance(value, bool)
        takes = "true or false"
    elif kind == "choice":
        ok = isinstance(value, str) and value in spec["choices"]
        takes = "one of " + ", ".join(spec["choices"])
    elif kind == "text":
        ok = isinstance(value, str) and len(value) <= TEXT_MAX
        takes = f"text of at most {TEXT_MAX} characters"
    elif kind == "number":
        low, high = spec.get("min"), spec.get("max")
        ok = (
            isinstance(value, int)
            and not isinstance(value, bool)
            and (low is None or value >= low)
            and (high is None or value <= high)
        )
        if low is not None and high is not None:
            takes = f"a whole number from {low} to {high}"
        elif low is not None:
            takes = f"a whole number of at least {low}"
        elif high is not None:
            takes = f"a whole number of at most {high}"
        else:
            takes = "a whole number"
    elif kind == "json":
        ok, takes = _fits_shape(spec["shape"], value)
    else:
        ok, takes = False, "a value the hub doesn't store"
    if ok:
        return None
    shown = json.dumps(value)
    return f"{setting_id} takes {takes}, not {shown if len(shown) <= 80 else shown[:77] + '...'}"


def _stored(key: str) -> dict[str, Any]:
    """What the handle changed from the defaults. A file that won't parse, and
    any value the table no longer takes, read as unchanged."""
    try:
        data = json.loads(_path(key).read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, UnsafePathError):
        logger.warning("unreadable personal settings for %s; reading the defaults", key)
        return {}
    values = data.get("values") if isinstance(data, dict) else None
    if not isinstance(values, dict):
        return {}
    return {k: v for k, v in values.items() if refusal(k, v) is None}


def read(handle: str) -> dict[str, Any]:
    """Every stored setting's value for ``handle``, its default filled in."""
    key = _key(handle)
    own = _stored(key) if key else {}
    return {sid: own.get(sid, spec["default"]) for sid, spec in STORED.items()}


def described(values: dict[str, Any]) -> list[dict[str, Any]]:
    """The stored settings' entries, each with its value."""
    return [{**spec, "value": values[sid]} for sid, spec in STORED.items()]


def change(handle: str, changes: dict[str, Any]) -> dict[str, Any]:
    """Apply ``changes`` (a null puts a setting back to its default), checked
    whole before anything is saved; returns every value, as :func:`read`."""
    key = _key(handle)
    if not key:
        msg = f"not a handle: {handle!r}"
        raise SettingRefused(msg)
    for sid, value in changes.items():
        # A null resets, so it only has to name a setting the hub stores.
        why = refusal(sid, value) if value is not None or sid not in STORED else None
        if why:
            raise SettingRefused(why)
    with _lock:
        own = _stored(key)
        for sid, value in changes.items():
            if value is None or value == STORED[sid]["default"]:
                own.pop(sid, None)
            else:
                own[sid] = value
        _write(key, own)
    return read(key)


def _write(key: str, own: dict[str, Any]) -> None:
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".settings.", suffix=".json")
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump({"version": 1, "values": own}, fh, indent=2, sort_keys=True)
        Path(tmp).replace(path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
