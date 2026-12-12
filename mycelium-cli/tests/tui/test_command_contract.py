# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Contract drift guard for the composer's ``/`` commands (TUI side). The
app runs the same commands from its own copy (``lib/composer-commands.ts``
and its neighbours), and both assert ``contracts/composer-commands.json``,
so ``/task fix it !`` files the same task from either, and the same line is
missing the same argument."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

from mycelium.tui.state.commands import capture, keys, machines, schedule
from mycelium.tui.state.commands.choices import Choice, match
from mycelium.tui.state.commands.offers import ENGINES
from mycelium.tui.state.commands.signatures import COMMANDS, Arg, missing, parse, usage

ROOT = Path(__file__).resolve().parents[3] / "contracts"
CONTRACT = json.loads((ROOT / "composer-commands.json").read_text("utf-8"))


def _arg(arg: Arg) -> dict[str, Any]:
    """An argument as the app declares it: what's left at its default is
    left out."""
    out: dict[str, Any] = {"name": arg.name}
    for name in ("optional", "rest", "names"):
        if getattr(arg, name):
            out[name] = True
    if arg.choices:
        out["choices"] = arg.choices
    out["about"] = arg.about
    if arg.missing:
        out["missing"] = arg.missing
    return out


def _choice(choice: Choice) -> dict[str, Any]:
    out: dict[str, Any] = {"value": choice.value}
    if choice.is_open:
        out["open"] = True
    if choice.about:
        out["about"] = choice.about
    return out


def _timing(timing: schedule.Timing) -> dict[str, Any]:
    match timing:
        case schedule.Every():
            kind = "every"
        case schedule.Daily():
            kind = "daily"
        case schedule.Custom():
            kind = "custom"
    return {"kind": kind, **asdict(timing)}


def test_the_same_commands_take_the_same_arguments() -> None:
    assert [
        {"name": c.name, "about": c.about, "args": [_arg(a) for a in c.args]} for c in COMMANDS
    ] == CONTRACT["commands"]
    assert {c.name: usage(c) for c in COMMANDS} == CONTRACT["usage"]


@pytest.mark.parametrize("case", CONTRACT["missing"], ids=lambda c: c["line"])
def test_the_same_argument_is_missing(case: dict[str, Any]) -> None:
    parsed = parse(case["line"])
    assert (parsed.command.name if parsed else None) == case["command"]
    assert (missing(parsed) if parsed else None) == case["missing"]


@pytest.mark.parametrize("case", CONTRACT["cursor"], ids=lambda c: f"{c['line']}@{c['cursor']}")
def test_the_cursor_is_in_the_same_argument(case: dict[str, Any]) -> None:
    parsed = parse(case["line"], case["cursor"])
    assert parsed is not None
    assert (parsed.arg.name if parsed.arg else None) == case["active"]
    assert (asdict(parsed.word) if parsed.word else None) == case["word"]
    assert [a.value if a else None for a in parsed.args] == case["args"]


@pytest.mark.parametrize("case", CONTRACT["capture"], ids=lambda c: c["input"])
def test_task_files_the_same_task(case: dict[str, Any]) -> None:
    read = capture.read(case["input"])
    assert read.title == case["title"]
    assert capture.request(read, "julia") == case["request"]
    assert capture.extra(read) == case["extra"]


def test_schedule_offers_the_same_timings() -> None:
    assert [_choice(c) for c in schedule.TIMINGS] == CONTRACT["schedule"]["timings"]
    assert _timing(schedule.DEFAULT) == CONTRACT["schedule"]["default_timing"]


@pytest.mark.parametrize("case", CONTRACT["schedule"]["cases"], ids=lambda c: c["line"])
def test_schedule_reads_the_same_schedule(case: dict[str, Any]) -> None:
    parsed = parse(case["line"])
    assert parsed is not None
    draft = schedule.draft(parsed)
    said = {
        k: v
        for k, v in (
            ("owner", draft.owner),
            ("timing", _timing(draft.timing) if draft.timing else None),
            ("prompt", draft.prompt),
        )
        if v is not None
    }
    assert said == case["draft"]
    timing = draft.timing or schedule.DEFAULT
    assert schedule.sends(timing) == case["sends"]
    assert schedule.words(timing) == case["words"]
    assert (schedule.name(draft.owner) if draft.owner else None) == case["name"]


@pytest.mark.parametrize("case", CONTRACT["schedule"]["custom"], ids=lambda c: c["text"])
def test_a_custom_timing_sends_the_same(case: dict[str, Any]) -> None:
    timing = schedule.Custom(case["text"])
    assert schedule.sends(timing) == case["sends"]
    assert schedule.words(timing) == case["words"]


def test_memories_and_threads_go_to_the_same_keys() -> None:
    contract = CONTRACT["keys"]
    assert list(keys.STANDARD_FOLDERS) == contract["standard_folders"]
    for case in contract["problems"]:
        assert keys.key_problem(case["key"]) == case["problem"], case["key"]
    for case in contract["threads"]:
        assert keys.thread_key(case["title"]) == case["key"], case["title"]
    for case in contract["choices"]:
        found = match(keys.choices(contract["known"], case["typed"]), case["typed"])
        assert [_choice(c) for c in found] == case["choices"], case["typed"]


def test_the_same_engines_and_the_hubs() -> None:
    assert [{"kind": e.value, "blurb": e.about} for e in ENGINES] == CONTRACT["engines"]
    hub = json.loads((ROOT / "engine-kinds.json").read_text("utf-8"))
    assert sorted(e.value for e in ENGINES) == sorted(hub["kinds"])


def test_handles_and_folders_are_taken_alike() -> None:
    for case in CONTRACT["handles"]:
        typed = case["typed"]
        assert (machines.handle(typed), machines.handle_valid(typed)) == (
            case["handle"],
            case["valid"],
        ), typed
    for case in CONTRACT["folders"]["expand"]:
        assert machines.expand(case["typed"], tuple(case["roots"])) == case["path"], case["typed"]
    for case in CONTRACT["folders"]["tilde"]:
        assert machines.tilde(case["path"]) == case["shown"], case["path"]
