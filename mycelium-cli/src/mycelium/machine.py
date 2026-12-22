# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The agents on this machine: what's running, what's wrong, and what to do.

Every herdr agent bound to a room here, however it got there (the runner
or a pane a person bound), read from herdr's registry
(which handle in which room is which pane, of which kind, in which folder) and
from herdr itself (which panes are open, and which have an agent running).

:func:`report` says each agent's state, whether herdr brings it back after
herdr restarts, and the problems with the command that fixes each.
``mycelium machine`` prints it, the runner sends it to the hub with every
heartbeat for the Machines page, and both act through the functions below.

An agent's own session is herdr's to keep: with herdr's integration for its
CLI installed, herdr restarts it in that session after herdr's server
restarts. What Mycelium does for an agent that stopped is :func:`restart` it,
as itself, in that same session when its CLI can resume one, and to catch up
from the room either way. The runner keeps every bound workspace
synced, so the one thing to say about syncing is whether the runner is up.
"""

from __future__ import annotations

import json
import shlex
import time
from contextlib import AbstractContextManager, nullcontext
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from mycelium.filesystem import get_mycelium_dir
from mycelium.integrations.herdr import HerdrBridge, HerdrError, HerdrPaneMapping, session_of
from mycelium.integrations.herdr.bridge import (
    MIN_VERSION,
    integration_for,
    too_old,
    version_tuple,
)
from mycelium.integrations.herdr.panes import Conflict, conflicts

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig

State = Literal["working", "idle", "blocked", "stopped", "gone", "unknown"]

#: herdr's agent states, as the report says them.
_STATES: dict[str, State] = {
    "working": "working",
    "idle": "idle",
    "done": "idle",
    "blocked": "blocked",
}
#: Where agents whose pane is gone, with no workspace to say, are grouped.
NOWHERE = "gone"
#: How many handles a problem names before it counts the rest.
NAMED = 4


class MachineError(Exception):
    """An action that couldn't be done, said for a person."""


# ── the report ───────────────────────────────────────────────────────────────


@dataclass
class Agent:
    """One agent on this machine."""

    handle: str
    room: str
    pane: str
    #: ``stopped``: its pane is open with nothing running in it. ``gone``: the pane closed.
    state: State
    #: The agent CLI, as herdr names its kind.
    kind: str | None = None
    folder: str | None = None
    workspace: str | None = None
    #: Whether herdr brings it back in its own session after herdr restarts
    #: (its CLI's herdr integration is current); ``None`` when unknown.
    restores: bool | None = None
    #: The agent CLI's own session, as herdr reports it now or last did; what a
    #: restart or a rename resumes.
    session: str | None = None

    @property
    def restartable(self) -> bool:
        """Stopped or gone, with the folder and kind to start it again."""
        return self.state in ("stopped", "gone") and bool(self.folder) and bool(self.kind)


@dataclass
class Unenrolled:
    """An agent CLI running in a herdr pane here that no room has yet: one the
    app can bring into a room (Members → Add, the runner's ``adopt`` job)."""

    pane: str
    kind: str | None = None
    state: State = "unknown"
    folder: str | None = None
    workspace: str | None = None
    workspace_label: str | None = None
    #: The pane's tab name, and a handle made from it.
    tab_label: str | None = None
    suggested_handle: str | None = None


def _suggest_handle(tab_label: str, kind: str | None) -> str | None:
    """A handle from a tab's name, or from the agent CLI when the tab has none."""
    from mycelium.commands.herdr import _sanitize_handle

    numbered = tab_label.strip().isdigit()
    return (
        _sanitize_handle("" if numbered else tab_label, "")
        or _sanitize_handle(kind or "", "")
        or None
    )


@dataclass
class Workspace:
    """A herdr workspace, and the room it's bound to."""

    id: str
    label: str
    room: str | None
    agents: list[Agent] = field(default_factory=list)


ProblemKind = Literal[
    "stopped",
    "lost",
    "runner_down",
    "wakes_stalled",
    "binding_failing",
    "no_restore",
    "herdr_update",
    "herdr_down",
]


@dataclass
class Problem:
    """Something wrong here, and the command that fixes it."""

    kind: ProblemKind
    text: str
    fix: str | None = None
    handles: list[str] = field(default_factory=list)


@dataclass
class Report:
    machine: str
    herdr: bool
    herdr_server: str | None
    herdr_client: str | None
    #: Whether this machine's runner is running, which keeps every bound
    #: workspace synced: agents hear their mentions, and the room sees them busy.
    runner: bool
    workspaces: list[Workspace]
    problems: list[Problem]
    #: herdr's integrations not current for agent CLIs with agents running here.
    missing_integrations: list[str] = field(default_factory=list)
    herdr_minimum: str = MIN_VERSION
    #: Agents running here that aren't in any room yet.
    unenrolled: list[Unenrolled] = field(default_factory=list)

    @property
    def agents(self) -> list[Agent]:
        return [a for w in self.workspaces for a in w.agents]

    def stopped(self, room: str | None = None) -> list[Agent]:
        """Every agent that can be restarted (in ``room``, when one is given)."""
        return [a for a in self.agents if a.restartable and room in (None, a.room)]

    def lost(self, room: str | None = None) -> list[Agent]:
        """Every gone pane with nothing to restart (in ``room``, when one is given)."""
        return [
            a
            for a in self.agents
            if a.state == "gone" and not a.restartable and room in (None, a.room)
        ]

    def find(self, handle: str, room: str | None = None) -> Agent:
        """The agent ``handle`` names (in ``room``, when two rooms share a handle)."""
        h = handle.lstrip("@")
        matches = [a for a in self.agents if a.handle == h and room in (None, a.room)]
        if not matches:
            raise MachineError(f"No agent @{h}{f' in {room}' if room else ''} on {self.machine}.")
        if len(matches) > 1:
            rooms = ", ".join(sorted(a.room for a in matches))
            raise MachineError(
                f"@{h} is in more than one room here ({rooms}); say which with --room."
            )
        return matches[0]

    def wire(self) -> dict[str, Any]:
        """The report as JSON, for ``--json`` and the runner's heartbeat."""
        body = asdict(self)
        for w, workspace in zip(body["workspaces"], self.workspaces, strict=True):
            for a, agent in zip(w["agents"], workspace.agents, strict=True):
                a["restartable"] = agent.restartable
                a["resumes"] = resumes(agent)
        return body


def report(
    *,
    bridge: HerdrBridge | None = None,
    machine: str | None = None,
    runner: bool | None = None,
    sync: dict[str, Any] | None = None,
) -> Report:
    """Every agent on this machine, read now. Never raises for herdr being down.

    ``runner`` says whether this machine's runner is running, and ``sync`` how
    its sync pass is doing (``Runner.sync_health``); the runner building its
    own report says both, anything else finds out.
    """
    from mycelium.runner.daemon import machine_label, read_sync

    bridge = bridge or HerdrBridge()
    machine = machine or machine_label()
    if runner is None:
        from mycelium.commands.runner import running_pid

        runner = running_pid() is not None
        sync = read_sync()

    herdr_up = bridge.available()
    client = bridge.version()
    server = bridge.server_version() if herdr_up else None
    live: dict[str, dict] = {}
    panes: dict[str, dict] = {}
    if herdr_up:
        try:
            live = {str(a["pane_id"]): a for a in bridge.list_agents() if a.get("pane_id")}
            panes = {str(p["pane_id"]): p for p in bridge.list_panes() if p.get("pane_id")}
        except HerdrError:
            herdr_up = False
    labels = bridge.workspace_labels() if herdr_up else {}
    bindings = bridge.registry.bindings()

    workspaces: dict[str, Workspace] = {}

    def workspace(wid: str) -> Workspace:
        if wid not in workspaces:
            gone = wid == NOWHERE
            workspaces[wid] = Workspace(
                id=wid,
                label="Panes that are gone" if gone else labels.get(wid) or wid,
                room=None if gone else bindings.get(wid),
            )
        return workspaces[wid]

    mappings = bridge.registry.all()
    recorded = {m.session: m.key for m in mappings if m.session}
    for mapping in mappings:
        agent = _agent(mapping, live, panes, herdr_up, recorded)
        if agent.workspace is None and agent.state != "gone":
            # herdr can't say where it is: under its room's workspace, if there's one.
            bound = [w for w, r in bindings.items() if r == agent.room]
            agent.workspace = bound[0] if len(bound) == 1 else None
        workspace(agent.workspace or NOWHERE).agents.append(agent)
    # A bound workspace with no agents yet still shows, with its room.
    for wid in bindings:
        workspace(wid)

    ordered = sorted(workspaces.values(), key=lambda w: (w.id == NOWHERE, w.label))
    for w in ordered:
        w.agents.sort(key=lambda a: a.handle)
    agents = [a for w in ordered for a in w.agents]
    missing = _restores(bridge, agents)
    mapped = {a.pane for a in agents}
    tabs = bridge.tab_labels() if live else {}
    unenrolled = sorted(
        (
            _unenrolled(pane, running, tabs, labels)
            for pane, running in live.items()
            if pane not in mapped
        ),
        key=lambda u: (u.workspace_label or "", u.pane),
    )
    return Report(
        machine=machine,
        herdr=herdr_up,
        herdr_server=server,
        herdr_client=client,
        runner=runner,
        workspaces=ordered,
        problems=_problems(
            agents, ordered, herdr_up, server, client, machine, missing, runner, sync
        )
        + (_binding_problems(conflicts(mappings, list(live.values()))) if herdr_up else []),
        missing_integrations=missing,
        unenrolled=unenrolled,
    )


def _unenrolled(
    pane: str, running: dict, tabs: dict[str, str], labels: dict[str, str]
) -> Unenrolled:
    kind = str(running.get("agent") or "") or None
    workspace = str(running.get("workspace_id") or "") or None
    tab_label = tabs.get(str(running.get("tab_id") or ""), "")
    return Unenrolled(
        pane=pane,
        kind=kind,
        state=_STATES.get(str(running.get("agent_status") or ""), "unknown"),
        folder=running.get("foreground_cwd") or running.get("cwd"),
        workspace=workspace,
        workspace_label=labels.get(workspace or "") or workspace,
        tab_label=tab_label or None,
        suggested_handle=_suggest_handle(tab_label, kind),
    )


def _agent(
    mapping: HerdrPaneMapping,
    live: dict[str, dict],
    panes: dict[str, dict],
    herdr_up: bool,
    recorded: dict[str, str] | None = None,
) -> Agent:
    pane, running = panes.get(mapping.pane), live.get(mapping.pane)
    # A session another binding has on record is that agent's: one resumed by
    # hand into this pane. A restart of this one never resumes it.
    there = session_of(running)
    if there and (recorded or {}).get(there, mapping.key) != mapping.key:
        there = None
    if not herdr_up:
        state: State = "unknown"
    elif running is not None:
        state = _STATES.get(str(running.get("agent_status") or ""), "working")
    elif pane is not None:
        state = "stopped"
    else:
        state = "gone"
    seen = running or pane or {}
    return Agent(
        handle=mapping.handle,
        room=mapping.room,
        pane=mapping.pane,
        state=state,
        kind=mapping.kind or (running or {}).get("agent"),
        folder=mapping.cwd or seen.get("foreground_cwd") or seen.get("cwd"),
        workspace=str(seen.get("workspace_id") or "") or None,
        session=there or mapping.session,
    )


def _binding_problems(found: list[Conflict]) -> list[Problem]:
    """A binding that names the wrong pane, or shares one, and what fixes it.

    Reported under ``binding_failing``, which every hub already reads, so a
    machine on a newer CLI never sends a hub a kind it refuses.
    """
    problems: list[Problem] = []
    for c in found:
        m, room = c.mapping, shlex.quote(c.mapping.room)
        if c.kind == "moved":
            problems.append(
                Problem(
                    "binding_failing",
                    f"@{m.handle} in {m.room} runs in herdr pane {c.pane} now, but its binding "
                    f"still names {m.pane}, so wakes and its status go to the old pane. Rebinding "
                    "follows it there. It also moves by itself on its next command.",
                    f"mycelium herdr map {m.handle} {c.pane} --room {room}",
                    [m.handle],
                )
            )
        elif c.kind == "taken" and c.other is not None:
            problems.append(
                Problem(
                    "binding_failing",
                    f"@{m.handle} in {m.room} is bound to herdr pane {m.pane}, which runs "
                    f"@{c.other.handle} ({c.other.room}) now, so nothing there is @{m.handle}'s. "
                    f"Unmapping forgets that pane. @{m.handle} stays in the room and can be "
                    "started again.",
                    f"mycelium herdr unmap {m.handle} --room {room}",
                    [m.handle],
                )
            )
        elif c.kind == "shared" and c.other is not None and m.key < c.other.key:
            problems.append(
                Problem(
                    "binding_failing",
                    f"herdr pane {c.pane} is bound to both @{m.handle} ({m.room}) and "
                    f"@{c.other.handle} ({c.other.room}), and nothing says which runs there, so "
                    "commands in it act as this computer instead. In that pane, claim it for the "
                    'agent it runs: `mycelium herdr claim <handle> --room "<room>"`.',
                    None,
                    [m.handle, c.other.handle],
                )
            )
    return problems


def _restores(bridge: HerdrBridge, agents: list[Agent]) -> list[str]:
    """Mark whether herdr brings each agent back; return the integrations it lacks.

    Only agents with a pane open count: a gone pane has nothing to restore.
    """
    current = bridge.integrations()
    if current is None:
        return []
    missing: set[str] = set()
    for agent in agents:
        if not agent.kind or agent.state in ("gone", "unknown"):
            continue
        name = integration_for(agent.kind)
        if name in current:  # herdr has an integration for this kind
            agent.restores = current[name]
            if not current[name]:
                missing.add(name)
    return sorted(missing)


def _names(agents: list[Agent]) -> str:
    handles = [f"@{a.handle}" for a in agents]
    if len(handles) > NAMED:
        return ", ".join(handles[:NAMED]) + f" and {len(handles) - NAMED} more"
    if len(handles) <= 2:
        return " and ".join(handles)
    return ", ".join(handles[:-1]) + f" and {handles[-1]}"


def _problems(
    agents: list[Agent],
    workspaces: list[Workspace],
    herdr_up: bool,
    server: str | None,
    client: str | None,
    machine: str,
    missing: list[str],
    runner: bool,
    sync: dict[str, Any] | None = None,
) -> list[Problem]:
    problems: list[Problem] = []
    if not herdr_up and agents:
        problems.append(
            Problem(
                "herdr_down",
                f"herdr isn't running on {machine}, so none of its agents can be reached.",
            )
        )
    stopped = [a for a in agents if a.state in ("stopped", "gone")]
    if restartable := [a for a in stopped if a.restartable]:
        problems.append(
            Problem(
                "stopped",
                f"{_names(restartable)} stopped. Restarting starts "
                f"{'it' if len(restartable) == 1 else 'each'} again in its folder, as itself, "
                "to catch up from the room.",
                "mycelium machine restart --all",
                [a.handle for a in restartable],
            )
        )
    # Said once, not once each: a machine that has run many agents has many old panes.
    if lost := [a for a in stopped if not a.restartable]:
        have, stay = ("has", "It stays") if len(lost) == 1 else ("have", "They stay")
        problems.append(
            Problem(
                "lost",
                f"{_names(lost)} {have} no pane any more and nothing to restart it from. "
                f"Unbinding forgets the pane. {stay} in the room.",
                "mycelium machine unbind --gone",
                [a.handle for a in lost],
            )
        )
    live = [
        a
        for w in workspaces
        if w.room
        for a in w.agents
        if a.state in ("working", "idle", "blocked")
    ]
    if not runner and live:
        problems.append(
            Problem(
                "runner_down",
                f"The runner isn't running on {machine}, so {_names(live)} won't be woken by "
                "mentions and the room can't see whether they're busy.",
                "mycelium runner --detach",
                [a.handle for a in live],
            )
        )
    if (stalled := _stalled(sync)) is not None:
        problems.append(
            Problem(
                "wakes_stalled",
                f"Wakes have stalled on {machine}: the runner has been stuck on one sync pass "
                f"for {stalled}, so {_names(live) if live else 'no agent here'} won't hear "
                "mentions until it ends. Its log (~/.mycelium/runner/runner.log) says where it is stuck; restarting "
                "the runner, or the desktop app, gets wakes going again.",
                "mycelium runner stop && mycelium runner --detach",
                [a.handle for a in live],
            )
        )
    for bad in _failing_bindings(sync):
        ws, room, error = bad["workspace"], bad["room"], bad["error"]
        here = next((w for w in workspaces if w.id == ws), None)
        problems.append(
            Problem(
                "binding_failing",
                f"Workspace {here.label if here else ws} can't sync with {room}: {error}. "
                "Agents opened there aren't added to the room, and closed ones aren't "
                "removed, until it syncs. Unbinding stops the runner syncing it; its "
                "agents stay in the room.",
                f"mycelium herdr unbind {ws}",
                [a.handle for a in here.agents] if here else [],
            )
        )
    if missing:
        without = [a for a in agents if a.restores is False]
        problems.append(
            Problem(
                "no_restore",
                f"If herdr restarts, {_names(without)} won't come back on "
                f"{'its' if len(without) == 1 else 'their'} own: herdr's integration for "
                f"{', '.join(missing)} isn't installed (or is out of date). Installing it adds a "
                "hook to that agent CLI's own settings.",
                "mycelium machine integrations --install",
                [a.handle for a in without],
            )
        )
    if (update := _herdr_update(server if herdr_up else None, client)) is not None:
        problems.append(update)
    return problems


def _failing_bindings(sync: dict[str, Any] | None) -> list[dict[str, str]]:
    """The bound workspaces the runner's last sync pass couldn't reconcile."""
    found = (sync or {}).get("bindings")
    if not isinstance(found, list):
        return []
    return [
        {k: str(b[k]) for k in ("workspace", "room", "error")}
        for b in found
        if isinstance(b, dict) and all(b.get(k) for k in ("workspace", "room", "error"))
    ]


def _stalled(sync: dict[str, Any] | None) -> str | None:
    """How long the runner's sync pass has been stuck, said for a person; ``None`` if it isn't."""
    if not sync:
        return None
    running, limit = sync.get("running_s"), sync.get("stall_s")
    if not isinstance(running, int | float) or not isinstance(limit, int | float):
        return None
    if running < limit:
        return None
    minutes = int(running // 60)
    if minutes < 1:
        return f"{int(running)} seconds"
    return f"{minutes} minute{'s' if minutes != 1 else ''}"


def _herdr_update(server: str | None, client: str | None) -> Problem | None:
    """What's out of date about herdr here, and how to bring it up to date.

    The server is what agents run in; the client is the ``herdr`` command. A
    newer client starts a newer server once the old one stops.
    """
    after = (
        "Restarting herdr's server stops the agents in it; those with herdr's integration "
        "come back on their own, and the rest can be restarted from here."
    )
    if too_old(client):
        return Problem(
            "herdr_update",
            f"herdr {client} is out of date. Mycelium needs {MIN_VERSION} or newer. {after}",
            "herdr update",
        )
    s, c = version_tuple(server), version_tuple(client)
    if s is not None and (too_old(server) or (c is not None and s < c)):
        why = (
            f"out of date: Mycelium needs {MIN_VERSION} or newer"
            if too_old(server)
            else "older than its client"
        )
        return Problem(
            "herdr_update",
            f"herdr's server is {server}, {why}. This machine has {client}, which starts when "
            f"the old server stops. {after}",
            "herdr server stop",
        )
    return None


# ── actions ──────────────────────────────────────────────────────────────────


def restart_prompt(agent: Agent, *, resumed: bool = False) -> str:
    """What a restarted agent is told: who it is, and to catch up from the room.

    ``resumed``: it came back in its own session, so it remembers its work and
    only needs what happened while it was stopped.
    """
    h, room = agent.handle, agent.room
    catch_up = (
        f"Run `mycelium await --room {room} --handle {h} --json --timeout 5` to catch up on "
        "what happened since your last turn"
    )
    later = "When a line starting with [mycelium] appears here later, do what it says."
    if resumed:
        return (
            f"[mycelium] You were restarted in your own session, so your conversation is "
            f"intact. You are still @{h} in the Mycelium room '{room}'. {catch_up}. {later}"
        )
    return (
        f"[mycelium] You are @{h}, a member of the Mycelium room '{room}'. You were restarted, "
        "so you don't remember what you were doing. If you have notes, `mycelium memory get "
        f"agents/{h}/notes` says how to work. Then {catch_up[0].lower()}{catch_up[1:]}, and "
        f"`mycelium board --room {room}` for your tasks. {later}"
    )


def rename_prompt(agent: Agent, old: str, *, resumed: bool = False) -> str:
    """What an agent restarted under a new handle is told: its new name, then catch up.

    ``resumed``: it came back in its own session, so it is told only its new name.
    """
    h, room = agent.handle, agent.room
    catch_up = f"mycelium await --room {room} --handle {h} --json --timeout 5"
    later = "When a line starting with [mycelium] appears here later, do what it says."
    if resumed:
        return (
            f"[mycelium] Your conversation was restored. You were @{old}; you've been renamed "
            f"to @{h} in the Mycelium room '{room}'. Use --handle {h} from now on (and --as "
            f"{h}). Run `{catch_up}` to catch up on what happened since. {later}"
        )
    return (
        f"[mycelium] You are @{h}, a member of the Mycelium room '{room}'. You were @{old}; "
        f"you were renamed and restarted, so you don't remember what you were doing. Your "
        f"notes and tasks moved with you: `mycelium memory get agents/{h}/notes` says how to "
        f"work. Then run `{catch_up}` to catch up, and `mycelium board --room {room}` for your "
        f"tasks. {later}"
    )


def resumes(agent: Agent) -> bool:
    """Whether a restart brings ``agent`` back in its own session: one is on
    record, and its agent CLI can be started in it."""
    from mycelium.integrations.agents import of_kind

    return bool(agent.session and agent.kind and of_kind(agent.kind).resume_args(agent.session))


def restart_command(agent: Agent) -> str:
    """What restarting ``agent`` does, said for a person to read before saying yes."""
    where = f"pane {agent.pane}" if agent.state == "stopped" else "a new pane beside its room's"
    how = "in its own session" if resumes(agent) else "in a new session"
    return (
        f"{agent.kind} in {_tilde(agent.folder or '.')}, {where}, as @{agent.handle} "
        f"in {agent.room}, {how}"
    )


def _live_elsewhere(bridge: HerdrBridge, session: str, pane: str) -> str | None:
    """The pane where ``session`` is already running, other than ``pane``, if any.

    One handle has one live session: two panes in one session would read and
    post as one member, each marking messages read for the other.
    """
    try:
        agents = bridge.list_agents()
    except HerdrError:
        return None
    return next(
        (
            str(a["pane_id"])
            for a in agents
            if session_of(a) == session and a.get("pane_id") and str(a["pane_id"]) != pane
        ),
        None,
    )


def restart(
    config: MyceliumConfig,
    agent: Agent,
    *,
    bridge: HerdrBridge | None = None,
    renamed_from: str | None = None,
    while_starting: AbstractContextManager[None] | None = None,
) -> str:
    """Start ``agent`` again in its pane (or a new one beside it), in its folder, as itself.

    ``while_starting`` is held while its agent CLI comes up, which can take a
    while: the runner lets go of its panes then, so its sync pass and the wakes
    it delivers don't wait on the start. The pane is mapped to the agent before
    that, so a pass that runs meanwhile knows whose it is.

    Returns the pane it runs in. The pane gets the agent's handle, room and hub
    in its environment first, as a pane the runner opens would, and its
    workspace is bound to the room again, so the runner syncs it. It comes
    back in its own session when one is on record and its CLI can resume it
    (:func:`resumes`), else in a new one, and is told which: a renamed agent
    (``renamed_from``) its new name, any other what happened while it was
    stopped. A session already running in another pane is never started a
    second time.
    """
    from mycelium.integrations.agents import of_kind
    from mycelium.integrations.herdr.starting import not_ready, start_unblocked

    if not agent.restartable:
        if agent.state not in ("stopped", "gone"):
            raise MachineError(f"@{agent.handle} is running ({agent.state}); nothing to restart.")
        raise MachineError(f"@{agent.handle} can't be restarted: no folder or agent CLI on record.")
    bridge = bridge or HerdrBridge()
    kind, folder = str(agent.kind), str(Path(str(agent.folder)).expanduser())
    if reason := not_ready(kind, "here"):
        raise MachineError(reason)
    resume = agent.session if resumes(agent) else None
    if resume and (elsewhere := _live_elsewhere(bridge, resume, agent.pane)):
        raise MachineError(
            f"@{agent.handle}'s session is already running in pane {elsewhere}. One handle "
            "has one live session: stop that one first."
        )
    prompt = (
        rename_prompt(agent, renamed_from, resumed=bool(resume))
        if renamed_from
        else restart_prompt(agent, resumed=bool(resume))
    )
    from mycelium.agent_credentials import MemberTokenRefused, agent_token_env

    try:
        # Its own token on a hub with auth on. Only the file's path, since a
        # stopped pane is given these as a typed `export`, which its screen shows.
        token = agent_token_env(config, agent.room, agent.handle)
    except MemberTokenRefused as e:
        raise MachineError(e.reason()) from e
    env = {
        "MYCELIUM_API_URL": config.server.api_url,
        "MYCELIUM_AGENT_HANDLE": agent.handle,
        "MYCELIUM_ROOM_ID": agent.room,
        **token,
        **of_kind(kind).launch_env(),
    }
    try:
        if agent.state == "stopped":
            pane = agent.pane
            exports = " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
            bridge.run_in_pane(pane, f"cd {shlex.quote(folder)} && export {exports}")
            workspace = agent.workspace
        else:
            workspace, pane = _new_pane(bridge, agent, folder, env, config.herdr.panes_per_tab)
        before = bridge.registry.get(agent.room, agent.handle)
        bridge.registry.set(
            HerdrPaneMapping(
                room=agent.room,
                handle=agent.handle,
                pane=pane,
                kind=kind,
                managed=bool(before and before.managed),
                cwd=folder,
                session=resume,
            )
        )
        if workspace and workspace not in bridge.registry.bindings():
            bridge.registry.bind(workspace, agent.room)
        with while_starting or nullcontext():
            start_unblocked(bridge, agent.handle, kind, pane, room=agent.room, resume=resume)
        bridge.prompt(pane, prompt, wait=False)
    except HerdrError as e:
        raise MachineError(f"herdr couldn't restart @{agent.handle}: {e}") from e
    return pane


def _new_pane(
    bridge: HerdrBridge, agent: Agent, folder: str, env: dict[str, str], per_tab: int
) -> tuple[str, str]:
    """``(workspace, pane)`` for an agent whose pane is gone: beside another of its room's.

    A workspace bound to its room that still has panes, else a new one bound to
    the room, so restarting several gone agents of a room opens one workspace.
    """
    try:
        panes = bridge.list_panes()
    except HerdrError:
        panes = []
    open_workspaces = {p.get("workspace_id") for p in panes}
    bound = [w for w, r in bridge.registry.bindings().items() if r == agent.room]
    return bridge.place_pane(
        agent.room,
        next((w for w in bound if w in open_workspaces), None),
        handle=agent.handle,
        cwd=folder,
        env=env,
        per_tab=per_tab,
    )


def rename(agent: Agent, name: str, *, bridge: HerdrBridge | None = None) -> None:
    """Set the name herdr shows for ``agent``; its handle in the room doesn't change."""
    try:
        (bridge or HerdrBridge()).rename_agent(agent.pane, name)
    except HerdrError as e:
        raise MachineError(f"herdr couldn't rename @{agent.handle}: {e}") from e


def unbind(agent: Agent, *, bridge: HerdrBridge | None = None) -> None:
    """Forget which pane ``agent`` is. It stays a member of its room."""
    (bridge or HerdrBridge()).registry.remove(agent.room, agent.handle)


def _tilde(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home) :] if path.startswith(home) else path


# ── herdr's integrations ─────────────────────────────────────────────────────
#
# Installing one writes a hook into that agent CLI's own settings, so Mycelium
# asks once and remembers the answer, and nothing installs one without a yes.


@dataclass
class Integrations:
    """herdr's version and integrations here, and the person's answer about them."""

    herdr_server: str | None
    herdr_client: str | None
    #: The running server is older than Mycelium needs: restarting it starts the client's.
    server_out_of_date: bool
    #: The ``herdr`` command is older than Mycelium needs: it has to be updated.
    client_out_of_date: bool
    #: For each agent CLI on PATH that herdr has an integration for, whether it's current.
    current: dict[str, bool]
    #: The answer to installing them: ``yes``, ``no``, or not asked yet.
    answer: Literal["yes", "no"] | None
    minimum: str = MIN_VERSION

    @property
    def missing(self) -> list[str]:
        return sorted(name for name, ok in self.current.items() if not ok)

    def wire(self) -> dict[str, Any]:
        return {**asdict(self), "missing": self.missing}


def _answer_path() -> Path:
    return get_mycelium_dir() / "herdr" / "restore.json"


def _answer() -> Literal["yes", "no"] | None:
    try:
        said = json.loads(_answer_path().read_text()).get("answer")
    except (OSError, ValueError, AttributeError):
        return None
    return said if said in ("yes", "no") else None


def _remember(answer: Literal["yes", "no"]) -> None:
    path = _answer_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"answer": answer, "at": time.time()}) + "\n")


def _available_integrations(bridge: HerdrBridge) -> set[str]:
    """The herdr integrations for the agent CLIs herdr finds installed here:
    herdr's answer, not ours. None when herdr can't say."""
    return bridge.available_integrations() or set()


def integrations(*, bridge: HerdrBridge | None = None) -> Integrations:
    """herdr's version, and its integrations for the agent CLIs herdr finds here."""
    bridge = bridge or HerdrBridge()
    client = bridge.version()
    server = bridge.server_version() if bridge.available() else None
    status = bridge.integrations() or {}
    wanted = _available_integrations(bridge)
    return Integrations(
        herdr_server=server,
        herdr_client=client,
        server_out_of_date=too_old(server),
        client_out_of_date=too_old(client),
        current={name: ok for name, ok in status.items() if name in wanted},
        answer=_answer(),
    )


def install_integrations(*, bridge: HerdrBridge | None = None) -> list[str]:
    """Install herdr's integration for each agent CLI here that lacks a current one.

    Remembers the yes; returns the integrations installed.
    """
    bridge = bridge or HerdrBridge()
    _remember("yes")
    done: list[str] = []
    for name in integrations(bridge=bridge).missing:
        try:
            bridge.install_integration(name)
        except HerdrError as e:
            raise MachineError(f"herdr couldn't install its {name} integration: {e}") from e
        done.append(name)
    return done


def decline_integrations() -> None:
    """Remember that the person doesn't want herdr's integrations, so they aren't asked again."""
    _remember("no")
