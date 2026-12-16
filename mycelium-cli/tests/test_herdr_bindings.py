# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A herdr binding that goes stale, and the agent recovering from it.

The sequence: two rooms, each with an agent bound to a pane. herdr restarts,
the person resumes each agent's conversation by hand, and one agent's session
lands in the pane the registry still says is the other's. A pane id alone said
who that was, so the agent was refused as itself (and a bare command would have
acted as the other). Its recorded session now says who it is.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from mycelium import caller
from mycelium.cli import app
from mycelium.config import MyceliumConfig
from mycelium.integrations.herdr import HerdrBridge, HerdrPaneMapping, HerdrRegistry
from mycelium.integrations.herdr.panes import claim_refusal, conflicts, owner_of, pane_for
from mycelium.machine import _binding_problems
from tests.test_herdr_bridge import ScriptedRunner, _ok, _proc

REVIEWER = HerdrPaneMapping(
    room="pricing", handle="reviewer", pane="w4:p3", kind="claude", session="sess-r"
)
BUILDER = HerdrPaneMapping(
    room="checkout", handle="builder", pane="w6:p3", kind="claude", session="sess-b"
)


def _running(pane: str, session: str, name: str | None = None) -> dict:
    agent = {
        "pane_id": pane,
        "agent": "claude",
        "agent_status": "working",
        "agent_session": {"kind": "id", "value": session},
    }
    if name:
        agent["name"] = name
    return agent


# After the resume: the builder's session runs in w4:p3, the pane still bound to
# the reviewer, and the reviewer isn't running anywhere yet.
RESUMED = [_running("w4:p3", "sess-b")]


def test_the_session_running_in_a_pane_says_whose_it_is_not_its_id():
    owner = owner_of("w4:p3", [REVIEWER, BUILDER], RESUMED)
    assert owner.mapping == BUILDER
    assert owner.moved


def test_a_binding_whose_session_runs_elsewhere_is_stale_for_the_pane_it_names():
    # Both running again, each in the other's old pane.
    agents = [_running("w4:p3", "sess-b"), _running("w6:p3", "sess-r")]
    assert owner_of("w6:p3", [REVIEWER, BUILDER], agents).mapping == REVIEWER
    plain = [
        REVIEWER,
        HerdrPaneMapping(room="checkout", handle="builder", pane="w4:p3", session="sess-b"),
    ]
    # Nothing on record for this pane's session: the binding naming it is
    # trusted, unless its own session runs elsewhere.
    assert owner_of(
        "w4:p3", plain, [_running("w4:p3", "sess-new"), _running("w9:p1", "sess-r")]
    ).stale == [REVIEWER]


def test_with_no_session_to_go_by_the_pane_is_trusted_and_herdrs_name_breaks_a_tie():
    a = HerdrPaneMapping(room="checkout", handle="coder", pane="w1:p3")
    b = HerdrPaneMapping(room="checkout", handle="designer", pane="w1:p3")
    assert owner_of("w1:p3", [a], []).mapping == a
    assert owner_of("w1:p3", [a, b], []).mapping is None
    assert owner_of("w1:p3", [a, b], [_running("w1:p3", "s", name="designer")]).mapping == b


def test_a_wake_goes_where_the_agents_session_runs_and_never_into_another_agents():
    assert pane_for(BUILDER, [REVIEWER, BUILDER], RESUMED) == "w4:p3"
    assert pane_for(REVIEWER, [REVIEWER, BUILDER], RESUMED) is None
    # Nothing known about who runs there: the pane it names, as before.
    assert pane_for(REVIEWER, [REVIEWER], []) == "w4:p3"


def test_machine_reports_the_moved_agent_and_the_taken_pane_with_the_fix():
    found = conflicts([REVIEWER, BUILDER], RESUMED)
    assert {(c.kind, c.mapping.handle) for c in found} == {
        ("moved", "builder"),
        ("taken", "reviewer"),
    }
    problems = _binding_problems(found)
    fixes = {p.fix for p in problems}
    assert "mycelium herdr map builder w4:p3 --room checkout" in fixes
    assert "mycelium herdr unmap reviewer --room pricing" in fixes
    assert all(p.kind == "binding_failing" for p in problems)


def test_two_bindings_on_one_pane_with_nothing_to_tell_them_apart_are_reported():
    a = HerdrPaneMapping(room="checkout", handle="coder", pane="w1:p3")
    b = HerdrPaneMapping(room="pricing", handle="designer", pane="w1:p3")
    problems = _binding_problems(conflicts([a, b], []))
    assert len(problems) == 1
    assert "both @coder" in problems[0].text
    assert "mycelium herdr claim" in problems[0].text


# ── the registry ────────────────────────────────────────────────────────────


def _bound(registry: HerdrRegistry, room: str, handle: str) -> HerdrPaneMapping:
    mapping = registry.get(room, handle)
    assert mapping is not None
    return mapping


def test_a_session_another_binding_recorded_is_never_copied_onto_this_panes(isolated_home: Path):
    registry = HerdrRegistry()
    registry.set(REVIEWER)
    registry.set(BUILDER)
    # The sync pass sees the builder's session working in the reviewer's pane.
    registry.note_sessions({"w4:p3": "sess-b"}, {"w4:p3": "sess-b"})
    assert _bound(registry, "pricing", "reviewer").session == "sess-r"
    # A session nobody has recorded still is.
    registry.note_sessions({"w6:p3": "sess-b2"})
    assert _bound(registry, "checkout", "builder").session == "sess-b2"


def test_a_registry_that_doesnt_parse_is_set_aside_not_saved_over_as_empty(isolated_home: Path):
    registry = HerdrRegistry()
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    registry.path.write_text("{not json")
    registry.set(BUILDER)
    assert registry.path.with_name("registry.json.unreadable").read_text() == "{not json"
    assert registry.get("checkout", "builder") is not None


# ── the agent in the pane ───────────────────────────────────────────────────


def _resumed_into_reviewers_pane(monkeypatch: pytest.MonkeyPatch) -> HerdrRegistry:
    registry = HerdrRegistry()
    registry.set(REVIEWER)
    registry.set(BUILDER)
    monkeypatch.setenv("HERDR_PANE_ID", "w4:p3")
    monkeypatch.delenv("MYCELIUM_AGENT_HANDLE", raising=False)
    monkeypatch.setattr(caller, "_live_agents", lambda: tuple(RESUMED))
    caller._WARNED.clear()
    return registry


def test_the_resumed_agent_is_itself_and_its_binding_follows_it(
    isolated_home: Path, monkeypatch, capsys
):
    registry = _resumed_into_reviewers_pane(monkeypatch)
    config = MyceliumConfig.load()
    assert caller.handle(config) == caller.Answer("builder", caller.PANE)
    assert caller.room(config) == caller.Answer("checkout", caller.PANE)
    assert _bound(registry, "checkout", "builder").pane == "w4:p3"
    assert "binding moved from w6:p3" in capsys.readouterr().err


def test_it_acts_as_itself_and_never_as_the_agent_the_pane_used_to_be(
    isolated_home: Path, monkeypatch
):
    _resumed_into_reviewers_pane(monkeypatch)
    config = MyceliumConfig.load()
    caller.credential(config, "builder")  # not refused
    with pytest.raises(caller.ActingAsOtherError) as refused:
        caller.credential(config, "reviewer")
    assert "mycelium herdr claim reviewer" in str(refused.value)
    assert "w4:p3" in str(refused.value)


def test_claim_binds_a_freed_pane_to_the_agent_named_when_no_session_was_on_record(
    isolated_home: Path, monkeypatch
):
    from mycelium.commands import herdr as herdr_cmd

    registry = HerdrRegistry()
    registry.set(HerdrPaneMapping(room="pricing", handle="reviewer", pane="w4:p3", kind="claude"))
    registry.set(HerdrPaneMapping(room="checkout", handle="builder", pane="w6:p3", kind="claude"))
    agent = _running("w4:p3", "sess-b")
    bridge = HerdrBridge(
        runner=ScriptedRunner(
            {
                "agent list": _proc(_ok({"agents": [agent]})),
                "agent get": _proc(_ok({"agent": agent})),
            }
        ),
        registry=registry,
    )
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/herdr")
    monkeypatch.setattr(herdr_cmd, "_bridge", lambda: bridge)
    monkeypatch.setenv("HERDR_PANE_ID", "w4:p3")
    claim = ["herdr", "claim", "builder", "--room", "checkout", "--yes"]
    # Nothing says this pane isn't the reviewer's, so it can't take the builder.
    result = CliRunner().invoke(app, claim)
    assert result.exit_code == 1, result.output
    assert "herdr unmap reviewer" in result.output
    # Once the person frees it from their own terminal, it can.
    registry.remove("pricing", "reviewer")
    result = CliRunner().invoke(app, claim)
    assert result.exit_code == 0, result.output
    bound = _bound(registry, "checkout", "builder")
    assert (bound.pane, bound.session) == ("w4:p3", "sess-b")

    # From then on, the pane is the builder's by its session.
    monkeypatch.setattr(caller, "_live_agents", lambda: (agent,))
    assert caller.handle(MyceliumConfig.load()) == caller.Answer("builder", caller.PANE)

    # And with nothing named, claim finds it by the session.
    registry.move("checkout", "builder", "w6:p3")
    result = CliRunner().invoke(app, ["herdr", "claim", "--room", "checkout", "--yes"])
    assert result.exit_code == 0, result.output
    assert _bound(registry, "checkout", "builder").pane == "w4:p3"


# ── claiming is never a way to act as another agent ─────────────────────────


def test_a_pane_can_claim_only_a_binding_whose_agent_isnt_running_anywhere():
    mappings = [REVIEWER, BUILDER]
    # The builder runs in its own pane; sessions nobody recorded run in the others.
    agents = [_running("w6:p3", "sess-b"), _running("w4:p3", "sess-new"), _running("w9:p1", "s")]
    assert (
        claim_refusal(BUILDER, "w9:p1", mappings, agents)
        == "@builder is running in herdr pane w6:p3."
    )
    # The reviewer runs nowhere, so its binding is stale and may be claimed.
    assert claim_refusal(REVIEWER, "w4:p3", mappings, agents) is None


def test_a_pane_running_one_agents_session_cant_be_claimed_for_another():
    refused = claim_refusal(REVIEWER, "w4:p3", [REVIEWER, BUILDER], RESUMED)
    assert refused is not None
    assert "this pane runs @builder" in refused


ALICE = HerdrPaneMapping(room="checkout", handle="alice", pane="w1:p1", kind="claude")
BOB = HerdrPaneMapping(
    room="checkout", handle="bob", pane="w2:p1", kind="claude", session="sess-bob"
)


@pytest.mark.parametrize(
    "running",
    [
        # herdr reports no session for alice's CLI.
        {"pane_id": "w1:p1", "agent": "claude", "agent_status": "idle"},
        # herdr reports one the registry hasn't recorded yet (before the next sync).
        _running("w1:p1", "sess-alice"),
    ],
)
def test_a_pane_bound_to_an_agent_with_no_session_on_record_cant_claim_a_stopped_one(running):
    # bob is stopped: its session runs nowhere, so only alice's binding stands in the way.
    refused = claim_refusal(BOB, "w1:p1", [ALICE, BOB], [running])
    assert refused is not None
    assert "this pane is bound to @alice" in refused
    # alice can still claim her own pane.
    assert claim_refusal(ALICE, "w1:p1", [ALICE, BOB], [running]) is None


def test_a_handle_nothing_has_bound_cant_be_claimed():
    refused = claim_refusal(None, "w4:p3", [REVIEWER], RESUMED)
    assert refused is not None
    assert "nothing on this computer is bound to that agent" in refused


def test_with_no_session_on_record_an_agent_running_in_its_pane_might_be_it():
    unknown = HerdrPaneMapping(room="checkout", handle="builder", pane="w6:p3")
    agents = [_running("w6:p3", "sess-x"), _running("w4:p3", "sess-y")]
    assert claim_refusal(unknown, "w4:p3", [unknown], agents) is not None
    assert claim_refusal(unknown, "w4:p3", [unknown], [_running("w4:p3", "sess-y")]) is None


def _herdr_with(
    monkeypatch: pytest.MonkeyPatch, registry: HerdrRegistry, agents: list[dict]
) -> None:
    from mycelium.commands import herdr as herdr_cmd

    bridge = HerdrBridge(
        runner=ScriptedRunner(
            {
                "agent list": _proc(_ok({"agents": agents})),
                "agent get": _proc(_ok({"agent": agents[0]})),
            }
        ),
        registry=registry,
    )
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/herdr")
    monkeypatch.setattr(herdr_cmd, "_bridge", lambda: bridge)


def test_claim_and_map_refuse_to_make_this_pane_an_agent_running_elsewhere(
    isolated_home: Path, monkeypatch
):
    registry = HerdrRegistry()
    registry.set(REVIEWER)
    registry.set(BUILDER)
    # The builder's pane runs the builder; the reviewer's runs the reviewer.
    _herdr_with(monkeypatch, registry, [_running("w4:p3", "sess-r"), _running("w6:p3", "sess-b")])
    monkeypatch.setenv("HERDR_PANE_ID", "w4:p3")
    for args in (
        ["herdr", "claim", "builder", "--room", "checkout", "--yes"],
        ["herdr", "map", "builder", "w4:p3", "--room", "checkout"],
        ["herdr", "map", "someone-new", "w4:p3", "--room", "checkout"],
    ):
        result = CliRunner().invoke(app, args)
        assert result.exit_code == 1, (args, result.output)
    assert _bound(registry, "checkout", "builder").pane == "w6:p3"
    assert registry.get("checkout", "someone-new") is None
    # Binding another pane from here is unchanged.
    result = CliRunner().invoke(app, ["herdr", "map", "someone-new", "w9:p1", "--room", "checkout"])
    assert result.exit_code == 0, result.output
