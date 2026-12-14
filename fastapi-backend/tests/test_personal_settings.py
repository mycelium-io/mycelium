# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A person's own settings: the table matches ``contracts/personal-settings.json``,
values are stored per handle with only what differs from the default, every
change is checked against the table, and a gated hub keeps them yours."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.services import personal_settings
from app.services.filesystem import get_data_dir

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "personal-settings.json").read_text()
)


def _url(handle: str) -> str:
    return f"/api/users/{handle}/settings"


def _file(handle: str) -> Path:
    return get_data_dir() / "preferences" / handle / "settings.json"


def test_the_table_is_the_contracts() -> None:
    assert CONTRACT["settings"] == personal_settings.SETTINGS
    assert CONTRACT["text_max"] == personal_settings.TEXT_MAX
    assert CONTRACT["json_max"] == personal_settings.JSON_MAX


def test_every_entry_is_well_formed() -> None:
    ids = [s["id"] for s in CONTRACT["settings"]]
    assert len(ids) == len(set(ids))
    for s in CONTRACT["settings"]:
        assert s["type"] in CONTRACT["types"]
        assert s["where"] in CONTRACT["where"]
        assert s["group"] in CONTRACT["groups"]
        assert s["label"]
        assert s["description"]
        if s["type"] == "choice":
            assert s["default"] in s["choices"]
        if s["type"] == "json":
            assert s["shape"] in CONTRACT["shapes"]
        if s["where"] != "device":
            assert personal_settings.refusal(s["id"], s["default"]) is None


def test_auto_pairing_is_a_setting_and_on() -> None:
    entry = next(s for s in CONTRACT["settings"] if s["id"] == "composer.auto-pair")
    assert entry["type"] == "bool"
    assert entry["default"] is True
    assert entry["where"] == "all"


@pytest.mark.asyncio
async def test_nothing_set_reads_every_default(client: AsyncClient) -> None:
    got = (await client.get(_url("avery"))).json()
    stored = [s for s in CONTRACT["settings"] if s["where"] != "device"]
    assert got["values"] == {s["id"]: s["default"] for s in stored}
    assert [s["id"] for s in got["settings"]] == [s["id"] for s in stored]
    assert all(s["value"] == s["default"] for s in got["settings"])
    assert "notifications.sound" not in got["values"]


@pytest.mark.asyncio
async def test_a_change_round_trips_and_stores_only_what_differs(client: AsyncClient) -> None:
    resp = await client.patch(
        _url("avery"), json={"composer.auto-pair": False, "general.send": "enter"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["values"]["composer.auto-pair"] is False
    got = (await client.get(_url("avery"))).json()
    assert got["values"]["composer.auto-pair"] is False
    # Beside the room folders, and the unchanged send key isn't written.
    assert json.loads(_file("avery").read_text())["values"] == {"composer.auto-pair": False}


@pytest.mark.asyncio
async def test_a_null_puts_a_setting_back(client: AsyncClient) -> None:
    await client.patch(_url("avery"), json={"general.long-paste": 500})
    resp = await client.patch(_url("avery"), json={"general.long-paste": None})
    assert resp.json()["values"]["general.long-paste"] == 10000
    assert json.loads(_file("avery").read_text())["values"] == {}


@pytest.mark.asyncio
async def test_shortcuts_and_imported_themes_follow_you(client: AsyncClient) -> None:
    themes = [{"id": "dusk", "name": "Dusk", "colors": {"bg": "#101820"}}]
    resp = await client.patch(
        _url("avery"),
        json={"keys.overrides": {"palette": ["mod+k"]}, "appearance.custom-themes": themes},
    )
    assert resp.status_code == 200, resp.text
    got = (await client.get(_url("avery"))).json()["values"]
    assert got["keys.overrides"] == {"palette": ["mod+k"]}
    assert got["appearance.custom-themes"] == themes


@pytest.mark.asyncio
async def test_each_person_has_their_own(client: AsyncClient) -> None:
    await client.patch(_url("avery"), json={"general.send": "mod-enter"})
    assert (await client.get(_url("blake"))).json()["values"]["general.send"] == "enter"


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"general.nope": True}, "is not a personal setting"),
        ({"notifications.sound": False}, "set on each machine"),
        ({"keys.overrides": {"palette": "mod+k"}}, "an object mapping each name"),
        ({"keys.overrides": ["mod+k"]}, "an object mapping each name"),
        ({"appearance.custom-themes": [{"id": "a"}, "b"]}, "a list of objects"),
        ({"appearance.custom-themes": [{"css": "x" * 70000}]}, "at most 65536 bytes"),
        ({"composer.auto-pair": "yes"}, "true or false"),
        ({"general.send": "shift-enter"}, "one of enter, mod-enter"),
        ({"general.long-paste": -1}, "at least 0"),
        ({"general.long-paste": 2.5}, "whole number"),
        ({"general.long-paste": True}, "whole number"),
        ({"general.time-zone": "x" * 201}, "at most 200"),
        ({"general.nope": None}, "is not a personal setting"),
    ],
)
@pytest.mark.asyncio
async def test_a_value_the_table_refuses_is_422(
    client: AsyncClient, change: dict, says: str
) -> None:
    resp = await client.patch(_url("avery"), json=change)
    assert resp.status_code == 422
    assert says in resp.json()["detail"]


@pytest.mark.asyncio
async def test_a_refused_change_saves_nothing(client: AsyncClient) -> None:
    resp = await client.patch(
        _url("avery"), json={"general.send": "mod-enter", "composer.auto-pair": "yes"}
    )
    assert resp.status_code == 422
    assert not _file("avery").exists()


@pytest.mark.asyncio
async def test_a_value_the_table_no_longer_takes_reads_as_the_default(
    client: AsyncClient,
) -> None:
    _file("avery").parent.mkdir(parents=True)
    _file("avery").write_text(
        json.dumps({"version": 1, "values": {"general.send": "shift-enter", "gone": 1}})
    )
    assert (await client.get(_url("avery"))).json()["values"]["general.send"] == "enter"
    _file("avery").write_text("{not json")
    assert (await client.get(_url("avery"))).status_code == 200


@pytest.mark.asyncio
async def test_a_handle_that_is_not_one_is_refused(client: AsyncClient) -> None:
    resp = await client.patch(_url("..%2Fescape"), json={"general.send": "enter"})
    assert resp.status_code in (403, 404, 422)
    assert not (get_data_dir().parent / "escape").exists()


@pytest.mark.asyncio
async def test_a_gated_hub_keeps_your_settings_yours(client: AsyncClient, as_principal) -> None:
    as_principal("avery", role="user")
    assert (
        await client.patch(_url("avery"), json={"general.send": "mod-enter"})
    ).status_code == 200

    as_principal("mallory")
    assert (await client.get(_url("avery"))).status_code == 403
    assert (await client.patch(_url("avery"), json={"general.send": "enter"})).status_code == 403

    as_principal("avery", role="user")
    assert (await client.get(_url("avery"))).json()["values"]["general.send"] == "mod-enter"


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
    if typed == "`" and left.endswith("``") and (len(left) == 2 or left[-3] == "\n"):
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
