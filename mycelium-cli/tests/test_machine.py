# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""This machine's agents: their state, what's wrong, restarting them, and herdr's integrations."""

from __future__ import annotations

import json
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest

from mycelium import machine
from mycelium.config import MyceliumConfig
from mycelium.integrations.herdr import HerdrBridge, HerdrPaneMapping
from tests.herdr_layout import HerdrLayout


class FakeHerdr:
    """herdr's CLI as the bridge calls it: agents, panes and workspaces, and what it was told."""

    def __init__(self) -> None:
        self.agents: list[dict] = []
        self.panes: list[dict] = []
        self.server = self.client = "0.9.3"
        #: Each integration herdr has, and whether it's current.
        self.integrations: dict[str, bool] = {"claude": False, "codex": False, "pi": False}
        self.calls: list[list[str]] = []
        self.layout = HerdrLayout(self._pane)

    def _pane(self, workspace: str) -> str:
        pane = f"{workspace}:p{sum(p['workspace_id'] == workspace for p in self.panes) + 1}"
        self.panes.append({"pane_id": pane, "workspace_id": workspace})
        return pane

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess:
        self.calls.append(args)
        head = " ".join(args[:2])
        if head == "status server":
            return self._text(args, f"status: running\nversion: {self.server}\n")
        if args == ["--version"]:
            return self._text(args, f"herdr {self.client}\n")
        if head == "integration status":
            return self._text(
                args,
                "".join(
                    f"{name}: {'current (v1)' if ok else 'not installed'} (/h/{name})\n"
                    for name, ok in self.integrations.items()
                ),
            )
        if head == "integration install":
            self.integrations[args[2]] = True
            return self._text(args, "")
        if head in ("pane run", "agent rename"):
            return self._text(args, "")
        result: object = {}
        if head == "agent list":
            result = {"agents": self.agents}
        elif head == "pane list":
            result = {
                "panes": [{**p, "tab_id": self.layout.tab_of(p["pane_id"])} for p in self.panes]
            }
        elif head == "workspace list":
            result = {"workspaces": [{"workspace_id": "w2", "label": "tome-dev"}]}
        elif head == "workspace create":
            self.layout.open_tab("w7", self._pane("w7"))
            result = {"workspace": {"workspace_id": "w7"}, "root_pane": {"pane_id": "w7:p1"}}
        elif (answer := self.layout.answer(args)) is not None:
            result = answer
        elif head == "agent start":
            result = {"agent": {"pane_id": args[args.index("--pane") + 1]}}
        return subprocess.CompletedProcess(args, 0, json.dumps({"result": result}), "")

    @staticmethod
    def _text(args: list[str], text: str) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(args, 0, text, "")

    def of(self, head: str) -> list[list[str]]:
        return [c for c in self.calls if " ".join(c[:2]) == head]


@pytest.fixture
def herdr(monkeypatch: pytest.MonkeyPatch, isolated_home: Path) -> FakeHerdr:
    monkeypatch.setattr("shutil.which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr("mycelium.integrations.herdr.starting.START_RETRY_S", 0)
    # The agent CLIs herdr finds installed here: Claude Code and Codex, not Pi.
    monkeypatch.setattr(machine, "_available_integrations", lambda _bridge: {"claude", "codex"})
    return FakeHerdr()


def _config() -> MyceliumConfig:
    config = MyceliumConfig()
    config.server.api_url = "http://hub:8000"
    return config


def _report(bridge: HerdrBridge, *, runner: bool = True) -> machine.Report:
    return machine.report(bridge=bridge, machine="mac", runner=runner)


def _setup(fake: FakeHerdr) -> HerdrBridge:
    """Workspace w2, bound to dependencies: @builder working, @reviewer's pane open but
    empty (herdr restarted), and @old's pane gone with no folder on record."""
    bridge = HerdrBridge(runner=fake)
    reg = bridge.registry
    reg.bind("w2", "dependencies")
    for handle, pane in (("builder", "w2:p1"), ("reviewer", "w2:p2")):
        reg.set(
            HerdrPaneMapping(
                room="dependencies",
                handle=handle,
                pane=pane,
                kind="claude",
                managed=True,
                cwd="/transit",
            )
        )
    reg.set(HerdrPaneMapping(room="dependencies", handle="old", pane="w2:p9", kind="claude"))
    fake.agents = [
        {"pane_id": "w2:p1", "workspace_id": "w2", "agent_status": "working", "agent": "claude"}
    ]
    fake.panes = [
        {"pane_id": "w2:p1", "workspace_id": "w2"},
        {"pane_id": "w2:p2", "workspace_id": "w2"},
    ]
    return bridge


# ── the report ───────────────────────────────────────────────────────────────


def test_each_agent_says_whether_it_runs_stopped_with_its_pane_or_lost_its_pane(herdr: FakeHerdr):
    r = _report(_setup(herdr))

    by = {a.handle: a for a in r.agents}
    assert [by[h].state for h in ("builder", "reviewer", "old")] == ["working", "stopped", "gone"]
    assert by["reviewer"].restartable
    assert not by["builder"].restartable  # running
    assert not by["old"].restartable  # nothing says which folder
    tome = next(w for w in r.workspaces if w.id == "w2")
    assert (tome.label, tome.room, [a.handle for a in tome.agents]) == (
        "tome-dev",
        "dependencies",
        ["builder", "reviewer"],
    )
    assert [a.handle for a in r.workspaces[-1].agents] == ["old"]  # "Panes that are gone"


def test_the_problems_each_come_with_the_command_that_fixes_them(herdr: FakeHerdr):
    herdr.server = "0.8.0"
    r = _report(_setup(herdr), runner=False)

    fixes = {p.kind: p.fix for p in r.problems}
    assert fixes == {
        "stopped": "mycelium machine restart --all",
        "lost": "mycelium machine unbind --gone",
        "runner_down": "mycelium runner --detach",
        "no_restore": "mycelium machine integrations --install",
        "herdr_update": "herdr server stop",
    }
    by = {p.kind: p for p in r.problems}
    assert by["stopped"].handles == ["reviewer"]
    assert by["runner_down"].handles == ["builder"]  # the one running: it won't hear mentions
    assert by["no_restore"].handles == ["builder", "reviewer"]  # not the gone one
    assert "Mycelium needs 0.9.3 or newer" in by["herdr_update"].text


def test_a_healthy_machine_has_nothing_to_fix(herdr: FakeHerdr):
    herdr.integrations["claude"] = True
    bridge = _setup(herdr)
    bridge.registry.remove("dependencies", "old")
    herdr.agents.append(
        {"pane_id": "w2:p2", "workspace_id": "w2", "agent_status": "idle", "agent": "claude"}
    )
    r = _report(bridge)
    assert r.problems == []
    assert {a.restores for a in r.agents} == {True}


def test_an_old_herdr_command_is_updated_not_restarted(herdr: FakeHerdr):
    herdr.server = herdr.client = "0.9.1"
    update = next(p for p in _report(_setup(herdr)).problems if p.kind == "herdr_update")
    assert update.text.startswith("herdr 0.9.1 is out of date. Mycelium needs 0.9.3 or newer.")
    assert update.fix == "herdr update"


# ── restarting ───────────────────────────────────────────────────────────────


def test_restarting_into_the_open_pane_sets_who_it_is_and_tells_it_to_catch_up(herdr: FakeHerdr):
    bridge = _setup(herdr)

    pane = machine.restart(_config(), _report(bridge).find("reviewer"), bridge=bridge)

    assert pane == "w2:p2"
    command = herdr.of("pane run")[0][3]
    assert command.startswith("cd /transit && export MYCELIUM_API_URL=http://hub:8000")
    assert (
        "MYCELIUM_AGENT_HANDLE=reviewer" in command and "MYCELIUM_ROOM_ID=dependencies" in command
    )
    start = herdr.of("agent start")[0]
    assert start[2:5] == ["reviewer_dependencies", "--kind", "claude"]
    prompt = herdr.of("agent prompt")[0][3]
    assert "You were restarted" in prompt
    assert "mycelium await --room dependencies --handle reviewer" in prompt
    kept = bridge.registry.get("dependencies", "reviewer")
    assert kept is not None and (kept.pane, kept.cwd, kept.managed) == ("w2:p2", "/transit", True)


def test_restarting_binds_its_workspace_again_so_the_runner_syncs_it(herdr: FakeHerdr):
    # The runner lets go of a workspace once none of its agents is live, which
    # is just what a herdr restart leaves behind.
    bridge = _setup(herdr)
    bridge.registry.unbind("w2")
    reviewer = _report(bridge).find("reviewer")
    machine.restart(_config(), reviewer, bridge=bridge)
    assert bridge.registry.bindings() == {"w2": "dependencies"}


def test_restarting_gone_agents_of_one_room_opens_one_workspace_for_them_all(herdr: FakeHerdr):
    bridge = HerdrBridge(runner=herdr)
    for handle in ("a", "b"):
        bridge.registry.set(
            HerdrPaneMapping(
                room="dependencies", handle=handle, pane=f"w9:{handle}", kind="codex", cwd="/w"
            )
        )
    r = _report(bridge)
    assert {a.state for a in r.agents} == {"gone"} and all(a.restartable for a in r.agents)

    machine.restart(_config(), r.find("a"), bridge=bridge)
    second = machine.restart(_config(), r.find("b"), bridge=bridge)

    assert len(herdr.of("workspace create")) == 1
    assert second.startswith("w7:")  # beside the first, in the workspace it opened
    assert bridge.registry.bindings() == {"w7": "dependencies"}
    assert herdr.of("agent start")[1][2:5] == ["b_dependencies", "--kind", "codex"]


def test_a_restart_resumes_the_session_on_record_after_its_pane_stopped(herdr: FakeHerdr):
    bridge = _setup(herdr)
    # herdr no longer reports @reviewer (its pane is a bare shell), but the
    # session the sync pass recorded while it ran is still on record.
    mapping = bridge.registry.get("dependencies", "reviewer")
    assert mapping is not None
    bridge.registry.set(replace(mapping, session="sess-9"))
    reviewer = _report(bridge).find("reviewer")
    assert reviewer.session == "sess-9" and machine.resumes(reviewer)
    assert "in its own session" in machine.restart_command(reviewer)

    machine.restart(_config(), reviewer, bridge=bridge)

    assert herdr.of("agent start")[0][-2:] == ["--resume", "sess-9"]
    prompt = herdr.of("agent prompt")[0][3]
    assert "your conversation is intact" in prompt and "You are still @reviewer" in prompt
    kept = bridge.registry.get("dependencies", "reviewer")
    assert kept is not None and kept.session == "sess-9"


def test_a_session_already_running_elsewhere_isnt_started_twice(herdr: FakeHerdr):
    bridge = _setup(herdr)
    mapping = bridge.registry.get("dependencies", "reviewer")
    assert mapping is not None
    bridge.registry.set(replace(mapping, session="sess-9"))
    herdr.agents.append(
        {
            "pane_id": "w3:p4",
            "workspace_id": "w3",
            "agent_status": "idle",
            "agent": "claude",
            "agent_session": {"kind": "id", "value": "sess-9"},
        }
    )
    with pytest.raises(machine.MachineError, match="already running in pane w3:p4"):
        machine.restart(_config(), _report(bridge).find("reviewer"), bridge=bridge)
    assert herdr.of("agent start") == []


def test_an_agent_cli_that_cant_resume_starts_a_new_session(herdr: FakeHerdr):
    bridge = HerdrBridge(runner=herdr)
    bridge.registry.set(
        HerdrPaneMapping(
            room="dependencies", handle="a", pane="w9:a", kind="codex", cwd="/w", session="sess-1"
        )
    )
    a = _report(bridge).find("a")
    assert not machine.resumes(a)
    assert "in a new session" in machine.restart_command(a)
    machine.restart(_config(), a, bridge=bridge)
    assert "--resume" not in herdr.of("agent start")[0]


def test_the_sync_pass_records_each_mapped_panes_session(herdr: FakeHerdr):
    from mycelium.commands.herdr import _collect_presence

    bridge = _setup(herdr)
    herdr.agents[0]["agent_session"] = {"kind": "id", "value": "sess-b"}
    _collect_presence(bridge, None)
    kept = bridge.registry.get("dependencies", "builder")
    assert kept is not None and kept.session == "sess-b"
    # A later write that doesn't say a session keeps it, for the same pane.
    bridge.registry.set(
        HerdrPaneMapping(room="dependencies", handle="builder", pane="w2:p1", kind="claude")
    )
    again = bridge.registry.get("dependencies", "builder")
    assert again is not None and again.session == "sess-b"


def test_a_fresh_idle_session_never_replaces_the_one_the_agent_worked_in(herdr: FakeHerdr):
    """herdr's server restarted and the pane came back running a new, empty
    session. The one kept is still the conversation a restart should resume,
    until the agent works in the new one."""
    from mycelium.commands.herdr import _collect_presence

    bridge = _setup(herdr)
    builder = herdr.agents[0]
    builder.update(agent_status="working", agent_session={"kind": "id", "value": "sess-worked"})
    _collect_presence(bridge, None)

    builder.update(agent_status="idle", agent_session={"kind": "id", "value": "sess-fresh"})
    for _ in range(3):
        _collect_presence(bridge, None)
    kept = bridge.registry.get("dependencies", "builder")
    assert kept is not None and kept.session == "sess-worked"

    # Once it takes a turn in the new session, that's the one it's in.
    builder["agent_status"] = "working"
    _collect_presence(bridge, None)
    kept = bridge.registry.get("dependencies", "builder")
    assert kept is not None and kept.session == "sess-fresh"


def test_herdr_names_are_scoped_by_room_and_fit_herdrs_rule():
    import re

    from mycelium.integrations.herdr import herdr_name

    rule = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
    assert herdr_name("mycelium-general", "reviewer") == "reviewer_mycelium-general"
    # The same handle in two rooms gets two names, so neither blocks the other.
    assert herdr_name("wow-forever-buddy", "reviewer") != herdr_name("mycelium-general", "reviewer")
    long_room = "a-room-whose-name-goes-on-for-a-very-long-time"
    for name in (
        herdr_name(long_room, "reviewer"),
        herdr_name(long_room, "a-handle-that-is-itself-quite-long-too"),
        herdr_name("Dependencies Room", "@3d-printer"),
    ):
        assert rule.match(name), name
    # Cut names stay unique per room and handle.
    assert herdr_name(long_room, "reviewer") != herdr_name(long_room + "-2", "reviewer")
    # An underscore in a handle or room can't move the split between them.
    assert herdr_name("x", "build_bot") != herdr_name("bot_x", "build")
    assert herdr_name("x", "build_bot").startswith("build-bot_x-")
    # Nor can two handles that differ only in what had to change.
    assert herdr_name("c", "a_b") != herdr_name("c", "a-b")
    assert herdr_name("c", "a-b") == "a-b_c"


def test_a_cli_that_needs_setting_up_isnt_restarted_into_its_sign_in(
    herdr: FakeHerdr, monkeypatch: pytest.MonkeyPatch
):
    from mycelium.integrations import agents

    kind = type(agents.of_kind("claude"))
    monkeypatch.setattr(kind, "not_ready", lambda _self: "Sign in first. Then try again.")
    bridge = _setup(herdr)
    with pytest.raises(machine.MachineError, match="can't start here yet. Sign in first"):
        machine.restart(_config(), _report(bridge).find("reviewer"), bridge=bridge)
    assert herdr.of("pane run") == []
    assert herdr.of("agent start") == []


def test_a_running_agent_isnt_restarted(herdr: FakeHerdr):
    bridge = _setup(herdr)
    with pytest.raises(machine.MachineError, match="running"):
        machine.restart(_config(), _report(bridge).find("builder"), bridge=bridge)


# ── rename and unbind ────────────────────────────────────────────────────────


def _two_rooms(fake: FakeHerdr) -> HerdrBridge:
    """``_setup``'s dependencies, plus room ``other`` in w3 with its own stopped and gone agents."""
    bridge = _setup(fake)
    bridge.registry.bind("w3", "other")
    bridge.registry.set(
        HerdrPaneMapping(
            room="other", handle="drafter", pane="w3:p1", kind="claude", managed=True, cwd="/o"
        )
    )
    bridge.registry.set(HerdrPaneMapping(room="other", handle="ghost", pane="w3:p9", kind="claude"))
    fake.panes.append({"pane_id": "w3:p1", "workspace_id": "w3"})
    return bridge


def test_stopped_and_lost_agents_narrow_to_a_room(herdr: FakeHerdr):
    r = _report(_two_rooms(herdr))
    assert sorted(a.handle for a in r.stopped()) == ["drafter", "reviewer"]
    assert [a.handle for a in r.stopped("dependencies")] == ["reviewer"]
    assert sorted(a.handle for a in r.lost()) == ["ghost", "old"]
    assert [a.handle for a in r.lost("other")] == ["ghost"]


def test_restart_all_in_a_room_leaves_other_rooms_alone(
    herdr: FakeHerdr, monkeypatch: pytest.MonkeyPatch
):
    from typer.testing import CliRunner

    from mycelium.commands import machine as cmd

    bridge = _two_rooms(herdr)
    restarted: list[str] = []
    monkeypatch.setattr(cmd, "report", lambda: _report(bridge))
    monkeypatch.setattr(cmd, "restart", lambda _config, a: restarted.append(a.handle) or a.pane)

    result = CliRunner().invoke(cmd.app, ["restart", "--all", "--room", "dependencies", "--yes"])
    assert result.exit_code == 0, result.output
    assert restarted == ["reviewer"]
    assert "dependencies" in result.output
    assert "other" not in result.output

    result = CliRunner().invoke(cmd.app, ["unbind", "--gone", "--room", "other", "--yes"])
    assert result.exit_code == 0, result.output
    assert bridge.registry.get("other", "ghost") is None
    assert bridge.registry.get("dependencies", "old") is not None


def test_renaming_changes_herdrs_name_and_unbinding_forgets_the_pane(herdr: FakeHerdr):
    bridge = _setup(herdr)
    r = _report(bridge)
    machine.rename(r.find("builder"), "Builder", bridge=bridge)
    assert herdr.of("agent rename")[0] == ["agent", "rename", "w2:p1", "Builder"]

    machine.unbind(r.find("old"), bridge=bridge)
    assert bridge.registry.get("dependencies", "old") is None
    assert bridge.registry.get("dependencies", "builder") is not None


# ── herdr's integrations ─────────────────────────────────────────────────────


def test_integrations_are_named_only_for_agent_clis_installed_here(herdr: FakeHerdr):
    state = machine.integrations(bridge=HerdrBridge(runner=herdr))
    assert state.current == {"claude": False, "codex": False}  # herdr doesn't find Pi
    assert (state.missing, state.answer) == (["claude", "codex"], None)


def test_which_agent_clis_are_installed_is_herdrs_answer(monkeypatch: pytest.MonkeyPatch):
    """``integration.list`` on herdr's socket: the ones it says are available,
    named as ``integration status`` names them. Nothing is looked for here."""
    bridge = HerdrBridge(runner=FakeHerdr())
    listed = {
        "integrations": [
            {"target": "claude", "available": True, "state": "outdated", "command": "claude"},
            {"target": "pi", "available": False, "state": "not_installed", "command": "pi"},
            {"target": "antigravity_cli", "available": True, "state": "current", "command": "agy"},
        ]
    }
    asked: list[str] = []
    monkeypatch.setattr(bridge, "api", lambda method, params=None: asked.append(method) or listed)
    assert bridge.available_integrations() == {"claude", "antigravity-cli"}
    assert asked == ["integration.list"]
    # A herdr that can't say offers none, rather than guessing.
    monkeypatch.setattr(bridge, "api", lambda method, params=None: None)
    assert bridge.available_integrations() is None
    assert machine._available_integrations(bridge) == set()


def test_installing_them_installs_each_missing_one_and_remembers_the_yes(herdr: FakeHerdr):
    bridge = HerdrBridge(runner=herdr)
    herdr.integrations["codex"] = True

    assert machine.install_integrations(bridge=bridge) == ["claude"]
    state = machine.integrations(bridge=bridge)
    assert (state.missing, state.answer) == ([], "yes")


def test_declining_is_remembered_and_installs_nothing(herdr: FakeHerdr):
    machine.decline_integrations()
    assert machine.integrations(bridge=HerdrBridge(runner=herdr)).answer == "no"
    assert herdr.of("integration install") == []


def test_the_state_says_whether_the_server_or_the_command_is_out_of_date(herdr: FakeHerdr):
    herdr.server = "0.8.0"
    state = machine.integrations(bridge=HerdrBridge(runner=herdr))
    assert (state.server_out_of_date, state.client_out_of_date) == (True, False)
    assert state.wire()["minimum"] == "0.9.3"
