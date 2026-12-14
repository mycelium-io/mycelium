# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium settings ls|get|set`` read and write your settings on the hub.

The stubbed hub below serves ``contracts/personal-settings.json`` the way the
hub does (defaults filled in, device settings left out, a null resetting), so
these tests hold the CLI to the contract rather than to a copy of it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from mycelium.cli import app as root_app
from tests.hub_answers import ok, refused

runner = CliRunner()

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "personal-settings.json").read_text()
)
GET = "mycelium_backend_client.api.users.get_personal_settings_api_users_handle_settings_get.sync_detailed"
PATCH = (
    "mycelium_backend_client.api.users."
    "patch_personal_settings_api_users_handle_settings_patch.sync_detailed"
)
STORED = [s for s in CONTRACT["settings"] if s["where"] != "device"]


@pytest.fixture(autouse=True)
def _home(isolated_home) -> None:  # noqa: ANN001
    """Every test runs under the temp ``~/.mycelium``."""


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A hub holding one person's changed settings; records who was asked."""
    from mycelium_backend_client.models import PersonalSettingsRead

    state: dict[str, Any] = {"own": {}, "handles": [], "patches": []}

    def answer():  # noqa: ANN202
        values = {s["id"]: state["own"].get(s["id"], s["default"]) for s in STORED}
        return PersonalSettingsRead.from_dict(
            {"values": values, "settings": [{**s, "value": values[s["id"]]} for s in STORED]}
        )

    def get(**kwargs: Any):  # noqa: ANN202
        state["handles"].append(kwargs["handle"])
        return ok(answer())

    def patch(**kwargs: Any):  # noqa: ANN202
        changes = kwargs["body"].to_dict()
        state["patches"].append(changes)
        for sid, value in changes.items():
            if sid == "general.send" and value not in (None, "enter", "mod-enter"):
                return refused(422, f"{sid} takes one of enter, mod-enter, not {json.dumps(value)}")
            if value is None:
                state["own"].pop(sid, None)
            else:
                state["own"][sid] = value
        return ok(answer())

    monkeypatch.setattr(GET, get)
    monkeypatch.setattr(PATCH, patch)
    return state


def test_ls_lists_every_setting_the_hub_stores(hub: dict[str, Any]) -> None:
    hub["own"]["composer.auto-pair"] = False
    result = runner.invoke(root_app, ["settings", "ls", "--as", "avery"])
    assert result.exit_code == 0, result.output
    for s in STORED:
        assert s["id"] in result.output
    assert "notifications.sound" not in result.output
    assert "default on" in result.output
    assert hub["handles"] == ["avery"]


def test_ls_json_is_each_entry_with_its_value(hub: dict[str, Any]) -> None:
    result = runner.invoke(root_app, ["settings", "ls", "--as", "avery", "--json"])
    assert result.exit_code == 0, result.output
    entries = json.loads(result.output)
    assert [e["id"] for e in entries] == [s["id"] for s in STORED]
    assert all(e["value"] == e["default"] for e in entries)


def test_get_prints_the_value_and_what_it_takes(hub: dict[str, Any]) -> None:
    result = runner.invoke(root_app, ["settings", "get", "general.send", "--as", "avery"])
    assert result.exit_code == 0, result.output
    assert "enter" in result.output
    assert "Takes enter, mod-enter" in result.output


def test_get_an_unknown_setting_names_the_ones_there_are(hub: dict[str, Any]) -> None:
    result = runner.invoke(root_app, ["settings", "get", "general.nope", "--as", "avery"])
    assert result.exit_code == 1
    assert "composer.auto-pair" in result.output


@pytest.mark.parametrize(
    ("setting", "typed", "sent"),
    [
        ("composer.auto-pair", "off", False),
        ("composer.auto-pair", "on", True),
        ("general.long-paste", "500", 500),
        ("general.send", "mod-enter", "mod-enter"),
        ("general.time-zone", "Europe/Paris", "Europe/Paris"),
        ("code.wrap", "off", False),
        ("keys.overrides", '{"palette": ["mod+k"]}', {"palette": ["mod+k"]}),
    ],
)
def test_set_sends_the_value_as_its_type(
    hub: dict[str, Any], setting: str, typed: str, sent: Any
) -> None:
    result = runner.invoke(root_app, ["settings", "set", setting, typed, "--as", "avery"])
    assert result.exit_code == 0, result.output
    assert hub["patches"] == [{setting: sent}]


def test_set_reset_sends_a_null(hub: dict[str, Any]) -> None:
    hub["own"]["general.send"] = "mod-enter"
    result = runner.invoke(root_app, ["settings", "set", "general.send", "--reset", "--as", "a"])
    assert result.exit_code == 0, result.output
    assert hub["patches"] == [{"general.send": None}]
    assert "enter" in result.output


def test_set_needs_a_value_or_reset_but_not_both(hub: dict[str, Any]) -> None:
    assert runner.invoke(root_app, ["settings", "set", "general.send"]).exit_code == 2
    both = runner.invoke(root_app, ["settings", "set", "general.send", "enter", "--reset"])
    assert both.exit_code == 2
    assert hub["patches"] == []


def test_a_refused_value_says_why(hub: dict[str, Any]) -> None:
    result = runner.invoke(
        root_app, ["settings", "set", "general.send", "shift-enter", "--as", "avery"]
    )
    assert result.exit_code == 1
    assert "one of enter, mod-enter" in result.output
