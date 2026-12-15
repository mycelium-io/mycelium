# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""This machine's UI settings in ``~/.mycelium/config.toml``: the table matches
``contracts/personal-settings.json``, ``mycelium config ui|get|set`` read and
write them checked against it, only what differs from a default is written,
and the composer's pairing examples follow the rules the contract states."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import toml
from typer.testing import CliRunner

from mycelium import ui_settings
from mycelium.cli import app as root_app
from mycelium.config import UiConfig

runner = CliRunner()

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "personal-settings.json").read_text()
)


@pytest.fixture
def home(isolated_home: Path) -> Path:
    return isolated_home


def _file(home: Path) -> dict:
    path = home / ".mycelium" / "config.toml"
    return toml.loads(path.read_text()) if path.exists() else {}


def _cli(*args: str):  # noqa: ANN202
    return runner.invoke(root_app, ["config", *args])


# ── the table ────────────────────────────────────────────────────────────────


def test_the_table_is_the_contracts() -> None:
    assert CONTRACT["settings"] == ui_settings.SETTINGS
    assert CONTRACT["text_max"] == ui_settings.TEXT_MAX
    assert CONTRACT["json_max"] == ui_settings.JSON_MAX


def test_every_entry_is_well_formed() -> None:
    ids = [s["id"] for s in CONTRACT["settings"]]
    assert len(ids) == len(set(ids))
    for s in CONTRACT["settings"]:
        assert s["type"] in CONTRACT["types"]
        assert s["where"] in CONTRACT["where"]
        assert s["group"] in CONTRACT["groups"]
        assert s["label"]
        assert s["description"]
        assert s["id"].count(".") == 1
        if s["type"] == "choice":
            assert s["default"] in s["choices"]
        if s["type"] == "json":
            assert s["shape"] in CONTRACT["shapes"]
        assert ui_settings.refusal(s["id"], s["default"]) is None


def test_each_group_of_ids_is_a_ui_table_in_the_config() -> None:
    tables = {s["id"].split(".")[0] for s in CONTRACT["settings"]}
    assert tables <= set(UiConfig.model_fields)


def test_auto_pairing_and_wrapping_are_on() -> None:
    by_id = {s["id"]: s for s in CONTRACT["settings"]}
    assert by_id["composer.auto-pair"]["default"] is True
    assert by_id["code.wrap"]["default"] is True
    assert by_id["composer.auto-pair"]["where"] == by_id["code.wrap"]["where"] == "all"


# ── the CLI ──────────────────────────────────────────────────────────────────


def test_nothing_set_lists_every_default(home: Path) -> None:
    result = _cli("ui", "--json")
    assert result.exit_code == 0, result.output
    entries = json.loads(result.output)
    assert [e["id"] for e in entries] == [s["id"] for s in CONTRACT["settings"]]
    assert all(e["value"] == e["default"] for e in entries)


def test_a_change_is_written_under_ui_and_only_what_differs(home: Path) -> None:
    assert _cli("set", "ui.composer.auto-pair", "off").exit_code == 0
    assert _cli("set", "ui.general.send", "enter").exit_code == 0
    ui = {k: v for k, v in _file(home)["ui"].items() if k != "public_host"}
    assert ui == {"composer": {"auto-pair": False}}
    got = _cli("get", "ui.composer.auto-pair")
    assert got.output.strip() == "off"
    listed = _cli("ui")
    assert "ui.composer.auto-pair" in listed.output
    assert "default on" in listed.output


@pytest.mark.parametrize(
    ("key", "typed", "stored"),
    [
        ("ui.general.long-paste", "500", 500),
        ("ui.general.time-zone", "Europe/Paris", "Europe/Paris"),
        ("ui.notifications.scope", "everything", "everything"),
        ("ui.keys.overrides", '{"palette": ["mod+k"]}', {"palette": ["mod+k"]}),
    ],
)
def test_each_type_is_written_as_its_type(home: Path, key: str, typed: str, stored: object) -> None:
    result = _cli("set", key, typed)
    assert result.exit_code == 0, result.output
    group, name = key.removeprefix("ui.").split(".")
    assert _file(home)["ui"][group][name] == stored
    got = json.loads(_cli("get", key, "--json").output)
    assert got == {"key": key, "value": stored}


def test_reset_puts_a_setting_back_and_leaves_no_empty_table(home: Path) -> None:
    _cli("set", "ui.code.wrap", "off")
    result = _cli("set", "ui.code.wrap", "--reset")
    assert result.exit_code == 0, result.output
    assert "code" not in _file(home).get("ui", {})
    assert _cli("get", "ui.code.wrap").output.strip() == "on"


def test_a_plain_ui_field_still_sets_as_before(home: Path) -> None:
    assert _cli("set", "ui.public_host", "mycelium.example.com").exit_code == 0
    assert _file(home)["ui"]["public_host"] == "mycelium.example.com"


@pytest.mark.parametrize(
    ("key", "typed", "says"),
    [
        ("ui.composer.nope", "on", "is not a UI setting"),
        ("ui.composer.auto-pair", "maybe", "takes on or off"),
        ("ui.general.send", "shift-enter", "one of enter, mod-enter"),
        ("ui.general.long-paste", "-1", "at least 0"),
        ("ui.general.long-paste", "2.5", "whole number"),
        ("ui.general.time-zone", "x" * 201, "at most 200"),
        ("ui.keys.overrides", '{"palette": "mod+k"}', "a list of strings"),
    ],
)
def test_a_value_a_setting_refuses_says_why_and_writes_nothing(
    home: Path, key: str, typed: str, says: str
) -> None:
    # `--` so a value like -1 isn't read as an option, as in a shell.
    result = _cli("set", "--", key, typed)
    assert result.exit_code != 0
    assert says in result.output
    assert "ui" not in _file(home)


def test_a_value_and_reset_together_is_refused(home: Path) -> None:
    assert _cli("set", "ui.code.wrap", "off", "--reset").exit_code != 0
    assert _cli("set", "ui.code.wrap").exit_code != 0
    assert "ui" not in _file(home)


def test_a_hand_edited_value_the_setting_refuses_reads_as_its_default(home: Path) -> None:
    (home / ".mycelium").mkdir(exist_ok=True)
    (home / ".mycelium" / "config.toml").write_text(
        '[ui.general]\nsend = "shift-enter"\n\n[ui.composer]\nauto-pair = false\n'
    )
    got = json.loads(_cli("ui", "--json").output)
    values = {e["id"]: e["value"] for e in got}
    assert values["general.send"] == "enter"
    assert values["composer.auto-pair"] is False


# ── the composer's pairs ─────────────────────────────────────────────────────


def _apply(before: str, typed: str) -> str:
    """The composer's pairs, as the contract states them, applied to one
    keystroke. A reference for the examples, not the composers' code."""
    p = CONTRACT["pairs"]
    if "«" in before:
        sel = before[before.index("«") + 1 : before.index("»")]
        pair = dict(p["pairs"]) | {c: c for c in p["wrap_only"]}
        return f"{typed}{sel}{pair[typed]}|" if typed in pair else f"{typed}|"
    left, right = before.split("|")
    nxt, prev = right[:1], left[-1:]
    closers = {c for _, c in p["pairs"]}
    if typed == "Backspace":
        opener = next((o for o, c in p["pairs"] if left.endswith(o) and right.startswith(c)), None)
        if opener:
            closer = dict(p["pairs"])[opener]
            return f"{left[: -len(opener)]}|{right[len(closer) :]}"
        return f"{left[:-1]}|{right}"
    if typed == p["tags"]["close_on"]:
        start = left.rfind("<")
        if start >= 0 and not left.endswith("/"):
            name = left[start + 1 :].split(" ")[0]
            if re.fullmatch(p["tags"]["tag_name"], name) and name.lower() not in p["tags"]["void"]:
                return f"{left}>|</{name}>{right}"
        return f"{left}>|{right}"
    if typed in closers and nxt == typed:
        return f"{left}{typed}|{right[1:]}"
    if typed == "`" and left.endswith("``") and (len(left) == 2 or left[-3] == "\n"):  # noqa: PLR2004
        return f"{left}`\n|\n```{right}"
    pair = dict(p["pairs"])
    if typed == "[" and left.endswith("[") and right.startswith("]"):
        return f"{left}[|]]{right[1:]}"
    if typed in p["never"] or typed not in pair or (nxt and nxt.isalnum()):
        return f"{left}{typed}|{right}"
    if pair[typed] == typed and prev.isalnum():
        return f"{left}{typed}|{right}"
    return f"{left}{typed}|{pair[typed]}{right}"


@pytest.mark.parametrize("example", CONTRACT["pairs"]["examples"], ids=lambda e: repr(e["before"]))
def test_each_pairing_example_follows_the_stated_rules(example: dict) -> None:
    assert _apply(example["before"], example["type"]) == example["after"]
