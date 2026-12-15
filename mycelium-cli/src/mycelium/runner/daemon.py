# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The runner: this machine, dialed in to the hub, starting agents on its host.

Three loops, each on its own thread:

- **hello**: what this machine has (the scan, whether its host is up, the
  folders agents may be started in), the agents it is running, and every agent
  on the machine (``mycelium.machine``'s report), re-sent as a heartbeat.
- **jobs**: a long-poll for what the app asked for (``launch``, ``stop``,
  ``scan``, ``restart``, ``rename``), done one at a time and
  reported back.
- **sync**: presence up and doorbells down for every agent in a workspace
  bound to a room on this machine, so they hear their turns.

A fourth, the **watchdog**, looks at the sync pass: one that runs past
``SYNC_STALL_S`` is logged with where every thread is, and every heartbeat says
when the last pass finished and how long the current one has run, so a stuck
runner reads as stuck rather than connected. What the runner does goes to
``runner.log`` (``mycelium.runner.log``), however it was started.

Where an agent runs is the host's business (``hosts.py``, picked by
``runner.host``). Everything else here is the same whichever host it is.

The runner only ever dials out, so it works behind NAT and against a hub
anywhere. A job names a framework from its own scan and a folder inside its
own roots; it never carries a command, so what the hub can ask of this machine
is exactly "start one of the agent CLIs you found, here".

Even that is asked of the person here first. Anyone who can reach a hub can
queue a job for any runner on it, so a launch or restart waits for a yes on
this machine (``approvals``) unless a device paired here signed it, within
what the pairing allows (``pairing``), or the runner trusts its hub: the
desktop app's own hub, which only this machine can reach, or one the person said to
trust with ``--trust-hub``. Scans and stops don't ask: a scan changes nothing,
and a stop only ends an agent this machine already agreed to start. A ``pair``
job doesn't ask either: it carries proof of a code only this machine printed.
"""

from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import secrets
import socket
import sys
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from mycelium import __version__, agent_credentials
from mycelium import machine as this_machine
from mycelium.agent_credentials import MemberTokenRefused, agent_token_env, member_token_path
from mycelium.client import sent_unparsed, typed_client
from mycelium.config import MyceliumConfig
from mycelium.filesystem import get_mycelium_dir
from mycelium.integrations import agents
from mycelium.integrations.agents import of_kind
from mycelium.integrations.herdr import (
    HerdrBridge,
    HerdrError,
    HerdrPaneMapping,
    herdr_name,
    session_of,
)
from mycelium.runner import approvals, frameworks, pairing
from mycelium.runner.hosts import (
    STEP_AGENT,
    STEP_SHELL,
    AgentHost,
    HerdrHost,
    HostError,
    OmnigentHost,
    StartHooks,
)
from mycelium.runner.log import failing, log, ms, open_log, recovered
from mycelium.runner.usage import Usage, end_foreground, total_ram_mb, write_private
from mycelium.terminal import Console
from mycelium.utils.process import pid_alive
from mycelium_backend_client import Client
from mycelium_backend_client.api.auth import whoami_api_whoami_get as whoami_api
from mycelium_backend_client.api.joins import (
    create_join_api_rooms_room_name_joins_post as joins_api,
)
from mycelium_backend_client.api.memory import (
    get_memory_api_rooms_room_name_memory_key_get as memory_api,
)
from mycelium_backend_client.api.runners import (
    next_job_api_runners_runner_id_jobs_next_get as next_job_api,
)
from mycelium_backend_client.api.runners import (
    report_job_api_runners_runner_id_jobs_job_id_patch as report_api,
)
from mycelium_backend_client.api.runners import (
    runner_goodbye_api_runners_runner_id_delete as goodbye_api,
)
from mycelium_backend_client.api.runners import runner_hello_api_runners_post as hello_api
from mycelium_backend_client.errors import UnexpectedStatus
from mycelium_backend_client.models import (
    JoinCreate,
    JoinRead,
    RunnerHello,
    RunnerJobReport,
    RunnerJobReportStatus,
    WhoamiRead,
)

#: Jobs that start something on this machine, or type into a terminal on it
#: (``adopt`` introduces an agent someone already has running; ``rename`` ends
#: one and starts it again under a new handle; ``resume`` starts one in an
#: earlier session of its CLI's), and so wait for a yes here.
ASK_FIRST = frozenset({"launch", "restart", "adopt", "rename", "resume"})
#: How much of an agent's instructions the question shows.
NOTES_PREVIEW = 400
#: The docs section on an agent CLI that isn't installed.
MISSING_CLI_DOC = (
    "https://mycelium-io.github.io/mycelium/guides.html#machines-when-the-agent-cli-isnt-found"
)
#: How long a paused agent has to stop working before it's told why, and how
#: often it's checked meanwhile.
PAUSE_SETTLE_S = 20.0
PAUSE_POLL_S = 0.5

#: How often the runner says hello when nothing else has.
HEARTBEAT_S = 10.0
#: How often what each agent uses is read again, and where it's written on this
#: machine, beside the runner's state (``runner_dir()``), for the desktop app.
USAGE_EVERY_S = 30.0
USAGE_FILE = "usage.json"
#: The states an agent has a process in, and so something to measure.
RUNNING = frozenset({"working", "idle", "blocked"})
#: How long one long-poll for a job is held by the hub.
POLL_S = 25.0
#: How often herdr presence and doorbells are synced.
SYNC_S = 3.0
#: How long to wait before dialing again after the hub was unreachable.
RETRY_S = 3.0
#: A sync pass running longer than this is stuck: no wakes go out until it ends.
SYNC_STALL_S = 30.0
#: How often the watchdog looks at the sync pass and writes ``sync.json``.
WATCH_S = 5.0
#: How often each running agent's token is looked at (``keep_credentials``).
CREDENTIALS_S = 60.0
#: A token with less than this left is renewed; the hub's last 30 days.
RENEW_BEFORE_S = 7 * 24 * 3600.0
#: How long an agent the hub gave no token is left before it's asked again.
NO_TOKEN_RETRY_S = 3600.0
#: A stopped agent is still listed for this long, so the app can start it again.
KEEP_STOPPED = timedelta(hours=24)
#: An agent waiting for input this long says how long, so the person knows it
#: is still waiting; nothing closes it, that is theirs to decide.
WAITING_LONG = timedelta(minutes=10)

#: herdr's state for an agent being adopted, as a tracked agent's status.
_ADOPTED_STATUS = {"idle": "idle", "done": "idle", "working": "working", "blocked": "blocked"}

_SLUG = re.compile(r"[^a-z0-9]+")
#: A UUID-shaped identity: an id, not a handle anyone reads.
_OPAQUE_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)


class JobError(Exception):
    """A job this runner could not do, said as a sentence for the app to show.

    ``result`` goes with the failure to the app: for a start, the step it
    stopped at and the terminal it left open.
    """

    def __init__(self, message: str, *, result: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.result = result


class _JobStart(StartHooks):
    """A start the hub asked for: each step is reported on its job, and the wait
    on the agent runs with the runner's pane lock let go.

    Only for a start running under that lock (``_do_and_report``), which
    ``unlocked`` gives back and takes again.
    """

    def __init__(self, runner: Runner, job_id: str) -> None:
        self._runner = runner
        self._job_id = job_id

    def step(self, step: str, ref: str | None = None) -> None:
        # The terminal to look at, never what it shows: that stays on the machine.
        result = {"step": step, "pane": ref} if ref else {"step": step}
        self._runner._report(self._job_id, "running", result, None)  # noqa: SLF001 - the job's own report

    def slow_shell(self, ref: str) -> None:
        # The terminal to look at, never what it shows: that stays on the machine.
        self._runner._report(  # noqa: SLF001 - the job's own report
            self._job_id, "running", {"step": STEP_SHELL, "slow": True, "pane": ref}, None
        )

    @contextlib.contextmanager
    def unlocked(self) -> Iterator[None]:
        # The pane is mapped by now, so a sync pass that runs meanwhile can't
        # take the agent for a new one; it only has to not wait out this start.
        panes = self._runner._panes  # noqa: SLF001
        panes.release()
        try:
            yield
        finally:
            panes.acquire()


def runner_dir() -> Path:
    path = get_mycelium_dir() / "runner"
    path.mkdir(parents=True, exist_ok=True)
    return path


# ── registration ──────────────────────────────────────────────────────────────
#
# Every runner says it is running the same way, however it was started:
# `mycelium runner` in a terminal, or the one inside the desktop app's supervisor.
# `runner.pid` holds the pid of the process it runs in (just the number, which
# older CLIs read too), and `runner.started-by` beside it says who started it,
# so a command that would signal that pid knows when it is the app's.

#: Who started a runner: a terminal (`mycelium runner`), or the desktop app.
TERMINAL, APP = "terminal", "app"

_PID, _STARTED_BY = "runner.pid", "runner.started-by"


def registered(base: Path | None = None) -> tuple[int, str] | None:
    """``(pid, started_by)`` of this machine's running runner, or ``None`` when none is."""
    folder = base or runner_dir()
    try:
        pid = int((folder / _PID).read_text().strip())
    except (OSError, ValueError):
        return None
    if not pid_alive(pid):
        return None
    try:
        started_by = (folder / _STARTED_BY).read_text().strip() or TERMINAL
    except OSError:
        started_by = TERMINAL
    return pid, started_by


def register(started_by: str, base: Path | None = None) -> None:
    """Say this process runs this machine's runner."""
    folder = base or runner_dir()
    (folder / _STARTED_BY).write_text(f"{started_by}\n")
    (folder / _PID).write_text(f"{os.getpid()}\n")


def unregister(base: Path | None = None) -> None:
    """Take back the registration, if it is this process's."""
    found = registered(base)
    if found is None or found[0] != os.getpid():
        return
    folder = base or runner_dir()
    for name in (_PID, _STARTED_BY):
        with contextlib.suppress(OSError):
            (folder / name).unlink()


def read_sync(path: Path | None = None) -> dict[str, Any] | None:
    """The sync health a running runner last wrote (``sync.json``), or ``None``.

    ``None`` when no runner wrote it, the one that did has exited, or it hasn't
    written for a while (and so says nothing about now).
    """
    path = path or runner_dir() / "sync.json"
    try:
        body = json.loads(path.read_text())
        pid, at = int(body["pid"]), datetime.fromisoformat(str(body["at"]))
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if datetime.now(UTC) - at > timedelta(seconds=WATCH_S * 6):
        return None
    if not pid_alive(pid):
        return None
    return body


def _stacks() -> str:
    """Where every thread in this process is, for a pass that is stuck."""
    names = {t.ident: t.name for t in threading.enumerate()}
    frames = sys._current_frames()  # noqa: SLF001 - the stdlib's way to see other threads
    return "\n".join(
        f"--- {names.get(ident, ident)}\n" + "".join(traceback.format_stack(frame)).rstrip()
        for ident, frame in frames.items()
    )


def machine_label() -> str:
    return socket.gethostname().removesuffix(".local") or "this machine"


def signed_out_message(hub: str) -> str:
    """What this machine needs when a hub with sign-in on refuses it: the one
    command that fixes it. The app and ``mycelium doctor`` say this."""
    return (
        f"This computer isn't signed in to {hub.rstrip('/')}. "
        "Run `mycelium login` in a terminal here."
    )


def _token_left(path: Path, now: float) -> float:
    """Seconds left on the token kept at ``path``; 0 when there's none or it says no expiry."""
    from mycelium.tokens import decode_claims

    try:
        token = path.read_text().strip()
    except OSError:
        return 0.0
    expires = decode_claims(token).get("exp") if token else None
    return float(expires) - now if isinstance(expires, int | float) else 0.0


def runner_id(path: Path | None = None) -> str:
    """This machine's runner id, made once and kept, so the app knows it across restarts."""
    path = path or runner_dir() / "id"
    try:
        existing = path.read_text().strip()
    except OSError:
        existing = ""
    if existing:
        return existing
    slug = _SLUG.sub("-", machine_label().lower()).strip("-")[:40] or "runner"
    rid = f"{slug}-{secrets.token_hex(2)}"
    path.write_text(rid + "\n")
    return rid


def intro_prompt(
    room: str, handle: str, *, has_notes: bool, join: tuple[str, str] | None = None
) -> str:
    """What a freshly started agent is told: who it is, where, and how turns reach it.

    ``join`` is ``(code, hub)`` for an agent whose environment doesn't say who it
    is: it joins first, so every command after acts as it.
    """
    who = f"[mycelium] You are @{handle}, a member of the Mycelium room '{room}'. "
    if join is not None:
        code, hub = join
        who += (
            f"First, in the folder you work in, run `mycelium join {code} --hub {hub}` "
            "(install the mycelium CLI first if it isn't there). That makes every "
            "mycelium command you run there act as you. "
        )
    who += "Run `mycelium skill print` and read it: it is how you take part in a room. "
    later = "When a line starting with [mycelium] appears here later, do what it says."
    if has_notes:
        return (
            who + f"Your notes say who you are and how to work: run `mycelium memory get "
            f"agents/{handle}/notes` and follow them. Then check the board "
            f"(`mycelium board --room {room}`) for what's going on. {later}"
        )
    return (
        who + f"Check the board (`mycelium board --room {room}`) for what's going on and "
        "anything assigned to you. Don't take a task nobody gave you; when one is yours, "
        f"claim it (`mycelium board claim <id> --room {room} --to @{handle}`) and post what "
        f'you do in its thread (`mycelium board send <id> --room {room} --as {handle} --body "..."`). '
        f"{later}"
    )


def pause_prompt(by: str, room: str) -> str:
    """What an agent whose turn a pause stopped is told, so it waits for the resume."""
    return (
        f"[mycelium] ⏸ Paused by @{by} from Mycelium (room '{room}'). This isn't a "
        "correction of your work. Stop where you are and don't start anything new. "
        "Leave files as they are. Post one line in your task's thread saying where you "
        "stopped, then wait. You'll get a \"resumed\" message when it's time to continue."
    )


@dataclass
class Tracked:
    """An agent this runner started, as it reports it."""

    handle: str
    room: str
    framework: str
    pane: str
    cwd: str | None
    started_at: str
    status: str = "starting"
    detail: str | None = None
    stopped_at: str | None = None
    workspace: str | None = None
    #: Its introduction, until it is idle enough to be handed it.
    intro: str | None = None
    #: Since when it has been waiting for input (``blocked``), and what its host
    #: said would help the person answer it.
    waiting_since: str | None = None
    waiting_note: str | None = None
    #: Already running in its pane before it joined (an ``adopt``), so stopping
    #: it from the app takes it out of the room but never closes its pane.
    adopted: bool = False
    #: Stopped because it exited where it ran, which is still open, so an agent
    #: started there again (a person restarting it by hand) is it, running again.
    exited: bool = False

    @property
    def live(self) -> bool:
        return self.status not in ("stopped", "failed")

    @property
    def key(self) -> str:
        return f"{self.room}/{self.handle}"

    def wire(self) -> dict:
        return {
            "handle": self.handle,
            "room": self.room,
            "framework": self.framework,
            "status": self.status,
            "pane": self.pane,
            "cwd": self.cwd,
            "started_at": self.started_at,
            "detail": self.detail,
        }


@dataclass
class State:
    """What survives a runner restart: its agents, and the herdr workspaces it opened."""

    agents: dict[str, Tracked] = field(default_factory=dict)
    #: room -> (workspace, the last pane opened there, which the next one splits)
    workspaces: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: workspace -> room, for every workspace this runner opened.
    owned: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> State:
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            return cls()
        agents = {}
        for entry in raw.get("agents", []):
            try:
                t = Tracked(**entry)
            except TypeError:
                continue
            agents[t.key] = t
        workspaces = {
            str(r): (str(w[0]), str(w[1]))
            for r, w in (raw.get("workspaces") or {}).items()
            if isinstance(w, list) and len(w) == 2
        }
        owned = {str(w): str(r) for w, r in (raw.get("owned") or {}).items()}
        return cls(agents=agents, workspaces=workspaces, owned=owned)

    def save(self, path: Path) -> None:
        body = {
            "agents": [asdict(a) for a in self.agents.values()],
            "workspaces": {r: list(w) for r, w in self.workspaces.items()},
            "owned": self.owned,
        }
        path.write_text(json.dumps(body, indent=2) + "\n")


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _tilde(path: Path) -> str:
    home = Path.home()
    return "~/" + str(path.relative_to(home)) if _inside(path, home) and path != home else str(path)


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


class Runner:
    """This machine's runner. ``run()`` blocks; ``stop()`` ends it from another thread."""

    def __init__(
        self,
        config: MyceliumConfig,
        *,
        roots: list[Path],
        bridge: HerdrBridge | None = None,
        host: AgentHost | None = None,
        rid: str | None = None,
        state_path: Path | None = None,
        log: Console | None = None,
        trust_hub: bool = False,
        on_request: Callable[[dict[str, Any]], None] | None = None,
        requests_base: Path | None = None,
        log_path: Path | None = None,
        pairings_base: Path | None = None,
        started_by: str = TERMINAL,
    ) -> None:
        self.config = config
        #: Who started it (:data:`TERMINAL` or :data:`APP`), said in its registration.
        self.started_by = started_by
        #: Start what the hub asks without asking here: only for a hub nobody else can reach.
        self.trust_hub = trust_hub
        #: Told of each question as it is asked (the desktop app shows it as a dialog).
        self.on_request = on_request
        self._requests_base = requests_base
        #: Where the devices paired with this machine are kept (``pairing.folder``).
        self._pairings_base = pairings_base
        self.roots = [r.expanduser().resolve() for r in roots]
        #: herdr's bridge: restarts, adoptions and the machine report go through
        #: herdr whichever host launches do.
        self.bridge = bridge or HerdrBridge()
        #: Where launched agents run (``runner.host``).
        self.host: AgentHost = host or (
            OmnigentHost(config.runner.omnigent_url, sync_every_s=SYNC_S)
            if config.runner.host == "omnigent"
            else HerdrHost(
                self.bridge, sync_every_s=SYNC_S, panes_per_tab=config.herdr.panes_per_tab
            )
        )
        self.id = rid or runner_id()
        self.label = machine_label()
        self.log = log or Console()
        self._state_path = state_path or runner_dir() / "state.json"
        #: Where the watchdog says how the sync pass is doing, for ``mycelium machine``.
        self._sync_path = self._state_path.with_name("sync.json")
        open_log(log_path or runner_dir() / "runner.log")
        self.state = State.load(self._state_path)
        #: Whether the host is up. Named ``herdr`` on the wire, which predates hosts.
        self.herdr = False
        self.found: list[frameworks.Found] = []
        self._lock = threading.RLock()
        #: Held while a job opens or closes panes; a sync pass waits it out,
        #: since it would enroll a pane it finds before the job maps it.
        self._panes = threading.Lock()
        self._stop = threading.Event()
        self.connected = False
        #: The hub has sign-in on and refused this machine's (401): nothing
        #: here can work until someone signs in on this computer, so the app
        #: and doctor say that rather than "stopped checking in".
        self.signed_out = False
        #: When the last heartbeat got through to the hub, as the runner saw it.
        self.last_hello_at: str | None = None
        #: ``(number, monotonic start)`` of the sync pass running now, if one is.
        self._pass: tuple[int, float] | None = None
        self._passes = 0
        #: The pass the watchdog has already reported stuck.
        self._stuck_pass = 0
        self.last_pass_at: str | None = None
        self.last_pass_ms: int | None = None
        self.sync_error: str | None = None
        #: ``{workspace: (room, error)}`` for each binding the last pass couldn't sync.
        self.failing_bindings: dict[str, tuple[str, str]] = {}
        #: ``{(room, handle): when to ask again}`` for agents the hub gave no token.
        self._no_token: dict[tuple[str, str], float] = {}
        #: ``{(room, handle): (can_reply, why)}`` for each agent here the
        #: runner has a verdict on, sent with every heartbeat.
        self.can_reply: dict[tuple[str, str], tuple[bool, str | None]] = {}
        #: What each agent's pane uses (``runner/usage.py``), read every
        #: ``USAGE_EVERY_S`` and written to ``usage.json`` on this machine for
        #: the desktop app. Never in a heartbeat: none of it goes to the hub.
        self._usage = Usage()
        self._usage_path = self._state_path.with_name(USAGE_FILE)
        self._usage_read_at = 0.0
        self._usage_by_pane: dict[str, dict[str, Any]] = {}
        #: ``{(room, handle): when it was last seen working}``, wall time, for
        #: how long it has been idle. An agent not seen working since the runner
        #: started has been idle at least since then.
        self._last_working: dict[tuple[str, str], float] = {}
        self._started_at = time.time()
        self._ram_total_mb = total_ram_mb()
        #: ``{(room, handle): when its token was last checked with the hub}``.
        self._checked: dict[tuple[str, str], float] = {}

    # ── what this machine has ────────────────────────────────────────────────

    def scan(self) -> list[frameworks.Found]:
        self.herdr = self.host.available()
        found = frameworks.scan(self.host.kinds() if self.herdr else None, host=self.host.name)
        from mycelium.runner.sessions import read_members

        self.found = frameworks.with_sessions(
            found, roots=self.roots, busy=self._busy_sessions(), members=read_members()
        )
        return self.found

    def _busy_sessions(self) -> set[str]:
        """The sessions an agent here is in, a member or not: they show as
        running, never as earlier sessions to bring in again."""
        busy = {m.session for m in self.bridge.registry.all() if m.session}
        try:
            busy |= {s for a in self.bridge.list_agents() if (s := session_of(a))}
        except HerdrError:
            pass
        return busy

    def hello_body(self) -> dict[str, Any]:
        with self._lock:
            agents = [a.wire() for a in self.state.agents.values()]
        return {
            "id": self.id,
            "label": self.label,
            "owner": self.owner(),
            "platform": f"{platform.system().lower()}-{platform.machine().lower()}",
            "version": __version__,
            "herdr": self.herdr,
            "host": self.host.name,
            "roots": [str(r) for r in self.roots],
            "frameworks": [f.wire() for f in self.found],
            "agents": agents,
            "machine": self.machine_report(),
            "sync": self.sync_health(),
            "pairings": [p.wire() for p in pairing.live(base=self._pairings_base)],
            "pairing_offers": pairing.live_offers(base=self._pairings_base),
            "credentials": self.credentials_report(),
        }

    def machine_report(self) -> dict[str, Any] | None:
        """Every agent on this machine, for the Machines page (``mycelium machine``'s report)."""
        if self.host.name != "herdr":
            return None
        try:
            report = this_machine.report(
                bridge=self.bridge, machine=self.label, runner=True, sync=self.sync_health()
            ).wire()
        except Exception as e:  # noqa: BLE001 - a heartbeat must not fail on its report
            failing(log, "machine report", f"couldn't read this machine's agents: {e}")
            self.log.print(f"[dim]couldn't read this machine's agents: {e}[/dim]")
            return None
        recovered(log, "machine report")
        self._count_subagents(report)
        self._note_usage(report)
        return report

    def _note_usage(self, report: dict[str, Any]) -> None:
        """What each agent here uses (RAM, CPU, processes, how long it has
        been idle) and this machine's memory, written to ``usage.json`` beside
        the runner's state for the desktop app on this machine to read. The
        report itself is left as it was: none of this goes to the hub.

        Read again every ``USAGE_EVERY_S``; a read that fails writes no numbers
        and never stops the heartbeat.
        """
        agents = [a for w in report.get("workspaces") or [] for a in w.get("agents") or []]
        now = time.time()
        for agent in agents:
            if agent.get("state") == "working":
                self._last_working[(agent.get("room"), agent.get("handle"))] = now
        if time.monotonic() - self._usage_read_at < USAGE_EVERY_S:
            return
        self._usage_read_at = time.monotonic()
        running = {a["pane"] for a in agents if a.get("pane") and a.get("state") in RUNNING}
        infos: dict[str, dict[str, Any]] = {}
        for pane in running:
            try:
                infos[pane] = self.bridge.process_info(pane)
            except HerdrError:
                continue
        try:
            self._usage_by_pane = self._usage.read(infos)
        except Exception as e:  # noqa: BLE001 - numbers are extra; the heartbeat goes anyway
            self.log.print(f"[dim]couldn't read what agents use: {e}[/dim]")
            self._usage_by_pane = {}
        rows = []
        for agent in agents:
            key = (agent.get("room"), agent.get("handle"))
            working = agent.get("state") == "working"
            since = self._last_working.get(key, self._started_at)
            pane = agent.get("pane") or ""
            used = self._usage_by_pane.get(pane) if pane in running else None
            rows.append(
                {
                    "room": agent.get("room"),
                    "handle": agent.get("handle"),
                    "pane": pane or None,
                    "state": agent.get("state"),
                    "idle_since": None
                    if working
                    else datetime.fromtimestamp(since, UTC).isoformat(timespec="seconds"),
                    **(used or {"ram_mb": None, "cpu": None, "up_s": None, "processes": []}),
                }
            )
        body = {
            "at": _now(),
            "runner": self.id,
            "ram_total_mb": self._ram_total_mb,
            "agents": rows,
        }
        try:
            write_private(self._usage_path, json.dumps(body))
        except OSError as e:
            self.log.print(f"[dim]couldn't write what agents use: {e}[/dim]")

    def _count_subagents(self, report: dict[str, Any]) -> None:
        """Each agent's open and finished subagent steps, as the session
        follower counted them: numbers only, so its subagents end when their
        steps do."""
        follower = getattr(self, "_follower", None)
        if follower is None:
            return
        opened = dict(follower.subagents_open)
        finished = dict(follower.subagents_finished)
        for workspace in report.get("workspaces") or []:
            for agent in workspace.get("agents") or []:
                key = (agent.get("room"), agent.get("handle"))
                agent["subagents_open"] = opened.get(key)
                agent["subagents_finished"] = finished.get(key)

    def _restartable(self, spec: dict[str, Any]) -> list[this_machine.Agent]:
        """The agents a ``restart`` job names, read now, each one restartable."""
        r = this_machine.report(bridge=self.bridge, machine=self.label, runner=True)
        try:
            if spec.get("all"):
                agents = r.stopped()
            else:
                agents = [
                    r.find(str(a.get("handle")), a.get("room")) for a in spec.get("agents") or []
                ]
        except this_machine.MachineError as e:
            raise JobError(str(e)) from e
        if not agents:
            raise JobError(f"No agent on {self.label} has stopped.")
        if not_ready := [a for a in agents if not a.restartable]:
            names = ", ".join(f"@{a.handle}" for a in not_ready)
            raise JobError(f"{names} can't be restarted: it's running, or nothing says how.")
        return agents

    @contextlib.contextmanager
    def _panes_let_go(self) -> Iterator[None]:
        """Let go of the panes while a job waits on an agent coming up, so the
        sync pass, and the wakes it delivers, don't wait on it. For a job run
        under the lock (``_do_and_report``), on a pane already mapped."""
        self._panes.release()
        try:
            yield
        finally:
            self._panes.acquire()

    def restart_agents(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Start stopped agents again, as themselves (``mycelium machine restart``).

        Says for each which session it came back in: its own, which keeps its
        conversation, or a new one, and why.
        """
        restarted: dict[str, str] = {}
        sessions: dict[str, str | None] = {}
        failed: dict[str, str] = {}
        for agent in self._restartable(spec):
            resume = agent.session if this_machine.resumes(agent) else None
            try:
                restarted[agent.handle] = this_machine.restart(
                    self.config, agent, bridge=self.bridge, while_starting=self._panes_let_go()
                )
            except this_machine.MachineError as e:
                failed[agent.handle] = str(e)
                log.warning("restart @%s failed: %s", agent.handle, e)
                continue
            sessions[agent.handle] = resume
            if resume:
                log.info("restart @%s: in its own session %s", agent.handle, resume)
            else:
                why = (
                    "no session on record"
                    if not agent.session
                    else f"{agent.kind} can't resume one"
                )
                log.info("restart @%s: in a new session (%s)", agent.handle, why)
        if failed and not restarted:
            raise JobError("; ".join(failed.values()))
        kept = sum(1 for s in sessions.values() if s)
        self.log.print(
            f"[green]restarted[/green] {', '.join('@' + h for h in restarted)}"
            f" [dim]({kept} of {len(restarted)} in their own session)[/dim]"
        )
        return {"restarted": restarted, "sessions": sessions, "failed": failed}

    def _renamable(self, spec: dict[str, Any]) -> this_machine.Agent:
        """The agent a ``rename`` job names, read now, with what it takes to start it again."""
        r = this_machine.report(bridge=self.bridge, machine=self.label, runner=True)
        try:
            agent = r.find(str(spec.get("handle")), spec.get("room"))
        except this_machine.MachineError as e:
            raise JobError(str(e)) from e
        if not agent.folder or not agent.kind:
            raise JobError(
                f"@{agent.handle} can't be restarted here: no folder or agent CLI on record."
            )
        return agent

    def _go_ahead(self, job_id: str) -> None:
        """Report a ``rename`` running, which is when the hub renames the agent.

        Raises ``JobError`` when the hub didn't (the name was taken meanwhile, or
        it can't be reached), so nothing here changes.
        """
        report = RunnerJobReport(status=RunnerJobReportStatus.RUNNING, result=None, error=None)
        try:
            with self._hub(timeout=15) as client:
                resp = sent_unparsed(report_api, client, self.id, job_id, body=report)
            if resp.status_code >= 400:  # noqa: PLR2004
                raise UnexpectedStatus(resp.status_code, resp.content)
        except (httpx.HTTPError, UnexpectedStatus) as e:
            raise JobError(f"Not renamed: the hub couldn't be reached ({e}).") from e
        # Only whether the hub failed the job matters here, so only that is read:
        # a job record shaped differently by a hub a version apart can't stop it.
        try:
            job = resp.json()
        except ValueError:
            job = {}
        if isinstance(job, dict) and job.get("status") == "failed":
            raise JobError(str(job.get("error") or "Not renamed."))

    def rename_agent(self, spec: dict[str, Any], job_id: str | None = None) -> dict[str, Any]:
        """Rename an agent this machine runs: the hub first, then a restart here.

        Called once the person here said yes. The hub renames the agent in the
        room when this job is reported running (:meth:`_go_ahead`), and only
        then is the agent touched, so a name taken while it waited leaves it
        running as it was. A running agent's environment says its old handle
        and can't be changed, so it is ended (its pane closed) and started
        again, in its folder, in a pane beside its room's, with the new handle
        in that pane's environment, and in its own session when its CLI can
        resume one, so it keeps its conversation. Its mapping (with that
        session) and its record here move too.
        """
        agent = self._renamable(spec)
        room, old, new = agent.room, agent.handle, str(spec.get("to"))
        if job_id is not None:
            self._go_ahead(job_id)
        # Its tab is named after its agents: say the new name there first, so the
        # pane it starts in beside them doesn't leave the old one behind.
        if agent.state != "gone":
            self.bridge.rename_in_tab(agent.pane, old, new)
        if agent.state not in ("stopped", "gone"):
            try:
                self.bridge.close_pane(agent.pane)
            except HerdrError as e:
                raise JobError(f"herdr couldn't end @{old} to restart it: {e}") from e
            agent = replace(agent, state="gone")
        self.bridge.registry.remove(room, old)
        renamed = replace(agent, handle=new)
        try:
            pane = this_machine.restart(self.config, renamed, bridge=self.bridge, renamed_from=old)
        except this_machine.MachineError as e:
            raise JobError(str(e)) from e
        with self._lock:
            tracked = self.state.agents.pop(f"{room}/{old}", None)
            if tracked is not None:
                tracked.handle, tracked.pane, tracked.status = new, pane, "starting"
                self.state.agents[tracked.key] = tracked
                self.state.save(self._state_path)
        self.log.print(f"[green]restarted[/green] @{old} as @{new} in {room}")
        return {"handle": new, "pane": pane}

    def owner(self) -> str | None:
        """Whose agents these are: this machine's identity when it reads as a handle.

        An identity that is an opaque id (an IdP subject, say) names no one a
        person would recognize on the roster, so the login name stands in.
        """
        import getpass

        me = self.config.get_current_identity()
        if me and me != "unknown" and not _OPAQUE_ID.match(me):
            return me
        try:
            login = _SLUG.sub("-", getpass.getuser().lower()).strip("-")
        except Exception:  # noqa: BLE001 - no login name leaves the agents unowned
            login = ""
        return login or None

    # ── talking to the hub ───────────────────────────────────────────────────

    def hello(self) -> bool:
        """Say hello (or heartbeat). ``False`` when the hub could not be reached."""
        self.refresh()
        body = RunnerHello.from_dict(self.hello_body())
        try:
            with self._hub(timeout=10) as client:
                # Only its status says anything: an answer a hub a version apart
                # shapes differently must never stop the heartbeat.
                resp = sent_unparsed(hello_api, client, body=body)
            if resp.status_code >= 400:  # noqa: PLR2004
                raise UnexpectedStatus(resp.status_code, resp.content)
        except (httpx.HTTPError, UnexpectedStatus) as e:
            refused = isinstance(e, UnexpectedStatus) and e.status_code == 401  # noqa: PLR2004
            if refused and not self.signed_out:
                log.warning("%s", signed_out_message(self.config.server.api_url))
                self.log.print(f"[yellow]{signed_out_message(self.config.server.api_url)}[/yellow]")
            elif self.connected:
                log.warning("lost the hub at %s: %s", self.config.server.api_url, e)
                self.log.print(f"[yellow]lost the hub:[/yellow] {e}")
            self.signed_out = refused
            self.connected = False
            return False
        if not self.connected:
            log.info("connected to %s as %s", self.config.server.api_url, self.id)
            self.log.print(f"[green]connected[/green] to {self.config.server.api_url} as {self.id}")
        self.signed_out = False
        self.connected = True
        self.last_hello_at = _now()
        return True

    def goodbye(self) -> None:
        try:
            with self._hub(timeout=5) as client:
                goodbye_api.sync_detailed(self.id, client=client)
        except httpx.HTTPError:
            pass

    def _report(
        self,
        job_id: str,
        status: str,
        result: dict | None,
        error: str | None,
        paired: dict[str, Any] | None = None,
    ) -> None:
        body: dict[str, Any] = {"status": status, "result": result, "error": error}
        if paired is not None:
            body["pairing"] = paired
        report = RunnerJobReport.from_dict(body)
        try:
            with self._hub(timeout=10) as client:
                # Reported once the hub takes it; what it answers with isn't read.
                resp = sent_unparsed(report_api, client, self.id, job_id, body=report)
            if resp.status_code >= 400:  # noqa: PLR2004
                raise UnexpectedStatus(resp.status_code, resp.content)
        except (httpx.HTTPError, UnexpectedStatus) as e:
            log.warning("job %s: couldn't report it %s to the hub: %s", job_id, status, e)
            self.log.print(f"[yellow]could not report job {job_id}:[/yellow] {e}")

    # ── agents ───────────────────────────────────────────────────────────────

    def refresh(self) -> None:
        """Read each tracked agent's state from its host; one the host no longer has has stopped."""
        if not self.herdr or not self.state.agents:
            return
        live = self.host.statuses()
        if live is None:
            return
        cutoff = datetime.now(UTC) - KEEP_STOPPED
        changed = False
        with self._lock:
            for key, agent in list(self.state.agents.items()):
                found = live.get(agent.pane)
                if agent.exited and found is not None:
                    # Started again where it exited: it's running, as itself.
                    agent.exited = False
                    agent.stopped_at = None
                    changed = True
                elif agent.status in ("stopped", "failed"):
                    if agent.exited and not self.host.still_open(agent.pane):
                        agent.exited = False
                        agent.detail = self.host.gone_detail
                        self.host.gone(agent)
                        changed = True
                    if agent.stopped_at and datetime.fromisoformat(agent.stopped_at) < cutoff:
                        del self.state.agents[key]
                        changed = True
                    continue
                elif found is None:
                    agent.status = "stopped"
                    agent.stopped_at = _now()
                    # Only a closed pane loses its mapping. A person who quits the
                    # agent and starts it again in its pane keeps the same member;
                    # forgetting the pane made the sync pass enroll it as a new one.
                    if self.host.still_open(agent.pane):
                        agent.exited = True
                        agent.detail = self.host.exited_detail
                    else:
                        agent.detail = self.host.gone_detail
                        self.host.gone(agent)
                    changed = True
                    continue
                before = (agent.status, agent.detail, agent.intro)
                # Not mid-turn: what herdr reads as idle, or can't read at all.
                ready = found[0] in ("idle", "running")
                if found[0] == "blocked":
                    self._mark_waiting(agent, self._at_first_run(agent))
                elif ready and (held := self._at_first_run(agent)):
                    self._mark_waiting(agent, held)
                else:
                    agent.status, agent.detail = found
                    agent.waiting_since = agent.waiting_note = None
                    if ready:
                        self._hand_intro(agent)
                if (agent.status, agent.detail, agent.intro) != before:
                    changed = True
            if changed:
                self.host.release(self.state)
                self.state.save(self._state_path)

    def framework(self, framework_id: str) -> agents.AgentKind:
        found = next((f for f in self.found if f.id == framework_id), None)
        if found is None:
            raise JobError(f"{framework_id} is not an agent CLI {self.label} knows.")
        # A kind herdr can start that the table doesn't know is started by
        # herdr's name for it, with nothing of Mycelium's added.
        known = agents.by_id(framework_id) or of_kind(framework_id)
        if not found.launchable or known.herdr_kind is None:
            host = self.host.name
            raise JobError(
                f"{host} can't start {found.name} here: {found.note or f'no {host} kind'}."
            )
        return known

    def folder(self, cwd: str | None) -> Path:
        """``cwd`` as a real folder inside one of the roots, or why it may not be used."""
        if not self.roots:
            raise JobError(f"{self.label} has no folders agents may start in.")
        if not cwd:
            return self.roots[0]
        path = Path(cwd).expanduser().resolve()
        if not any(_inside(path, root) for root in self.roots):
            raise JobError(f"{cwd} is outside the folders {self.label} may start agents in.")
        if not path.is_dir():
            raise JobError(f"{cwd} is not a folder on {self.label}.")
        return path

    def resumable(self, spec: dict[str, Any]) -> tuple[agents.AgentKind, Path, str]:
        """The agent CLI, folder and session a ``resume`` job names, once this
        machine can bring that session into a room; else why not, before anyone
        is asked. The session must be one its CLI lists in that folder here, so
        a job can't start a CLI in whatever session id it names."""
        known = self.framework(str(spec.get("framework")))
        cwd = self.folder(spec.get("cwd"))
        session = str(spec.get("session") or "")
        if not self.host.resumes:
            raise JobError(f"{self.host.name} can't bring an earlier session into a room.")
        if not session or not known.resume_args(session):
            raise JobError(f"{known.name}'s earlier sessions can't be brought into a room.")
        if not any(
            s.get("id") == session and Path(str(s.get("folder"))).expanduser().resolve() == cwd
            for s in known.list_sessions() or []
        ):
            raise JobError(f"{known.name} has no such session in {_tilde(cwd)} on {self.label}.")
        return known, cwd, session

    def resume(self, spec: dict[str, Any], job_id: str | None = None) -> dict[str, Any]:
        """Start @``handle`` in an earlier session of its agent CLI's, where it left off."""
        _known, cwd, session = self.resumable(spec)
        return self.launch({**spec, "cwd": str(cwd)}, job_id, session=session)

    def pane_env(self, room: str, handle: str) -> dict[str, str]:
        # A host that tells an agent who it is by a join code takes no
        # environment; the code gives it its token.
        try:
            token = {} if self.host.joins else agent_token_env(self.config, room, handle)
        except MemberTokenRefused as e:
            # Started anyway, the agent could do nothing on this hub: the
            # start stops here, before anything opens, and the app says why.
            raise JobError(e.reason(), result={"why": "signin", "detail": e.reason()}) from e
        return {
            "MYCELIUM_API_URL": self.config.server.api_url,
            "MYCELIUM_AGENT_HANDLE": handle,
            "MYCELIUM_ROOM_ID": room,
            # Marks the pane as an agent's: the CLI never uses the person's
            # sign-in here (``caller.in_agent_pane``).
            "MYCELIUM_AGENT_PANE": handle,
            # So the agent acts as itself on a hub with auth on: its own token,
            # in a file (``agent_credentials.issue_member_token``).
            **token,
        }

    def join_code(self, room: str, handle: str) -> str:
        """A join code for ``@handle``, asked of the hub as this machine's owner."""
        try:
            with self._hub(timeout=15) as client:
                resp = joins_api.sync_detailed(room, client=client, body=JoinCreate(handle=handle))
        except httpx.HTTPError as e:
            raise JobError(f"couldn't ask the hub for a join code for @{handle}: {e}") from e
        if not isinstance(resp.parsed, JoinRead):
            said = resp.content.decode(errors="replace")[:200]
            raise JobError(f"the hub wouldn't give a join code for @{handle}: {said}")
        return resp.parsed.code

    def notes(self, room: str, handle: str) -> str | None:
        """An agent's notes as the hub has them, or ``None`` when it has none."""
        try:
            with self._hub(timeout=10) as client:
                # Only its value is read: notes a hub a version apart shapes
                # differently are still the agent's notes.
                resp = sent_unparsed(memory_api, client, room, f"agents/{handle}/notes")
        except httpx.HTTPError:
            return None
        if resp.status_code >= 400 or resp.content in (b"", b"null"):  # noqa: PLR2004
            return None
        try:
            body = resp.json()
        except ValueError:
            log.warning("@%s's notes in %s couldn't be read: %.200s", handle, room, resp.text)
            return None
        value = body.get("value") if isinstance(body, dict) else None
        if not value:
            return None
        return value if isinstance(value, str) else json.dumps(value)

    def has_notes(self, room: str, handle: str) -> bool:
        return self.notes(room, handle) is not None

    def launch(
        self, spec: dict[str, Any], job_id: str | None = None, *, session: str | None = None
    ) -> dict[str, Any]:
        """Start one agent on this machine's host, as ``@handle`` in ``room``, and tell it who it is.

        ``job_id`` is the hub's job when the start runs as one, under the pane
        lock: its steps are reported on it as they're reached. ``session`` is an
        earlier session of its CLI's to start it in (:meth:`resume`).
        """
        if not self.herdr:
            raise JobError(
                f"{self.host.name} isn't running on {self.label}. Start it, then try again."
            )
        room, handle = str(spec["room"]), str(spec["handle"])
        known = self.framework(str(spec["framework"]))
        cwd = self.folder(spec.get("cwd"))
        key = f"{room}/{handle}"
        with self._lock:
            running = self.state.agents.get(key)
            if running is not None and running.live and self.host.alive(running.pane):
                return {"pane": running.pane, "already": True}
        # A CLI that would open on a first-run screen (a sign-in) is told to the
        # person before anything starts, rather than started into a screen its
        # introduction and wakes can't get past.
        if reason := known.not_ready():
            raise JobError(
                f"{known.name} can't start on {self.label} yet. {reason}",
                result={"why": "setup", "detail": reason},
            )
        if spec.get("worktree") and not self.host.worktrees:
            from mycelium.runner.worktrees import WorktreeError, member_worktree

            try:
                cwd = member_worktree(cwd, room, handle)
            except WorktreeError as e:
                raise JobError(str(e)) from e

        join = (
            (self.join_code(room, handle), self.config.server.api_url) if self.host.joins else None
        )
        intro = intro_prompt(room, handle, has_notes=self.has_notes(room, handle), join=join)
        try:
            started = self.host.start(
                self.state,
                room=room,
                handle=handle,
                kind=known.herdr_kind or known.id,
                cwd=cwd,
                env=self.pane_env(room, handle),
                intro=intro,
                hooks=_JobStart(self, job_id) if job_id else None,
                session=session,
            )
        except HostError as e:
            raise self._start_failed(e, known, handle) from e
        agent = Tracked(
            handle=handle,
            room=room,
            framework=known.id,
            pane=started.ref,
            cwd=started.cwd or str(cwd),
            started_at=_now(),
            status=started.status or "running",
            workspace=started.workspace,
            intro=intro if started.intro_pending else None,
        )
        self._said_passed(agent, started.passed)
        if agent.status == "blocked":
            self._mark_waiting(agent, self._at_first_run(agent))
        with self._lock:
            self.state.agents[key] = agent
            self.state.save(self._state_path)
        result: dict[str, Any] = {"pane": started.ref}
        if started.workspace:
            result["workspace"] = started.workspace
        if started.passed:
            # What was answered for the person, for the app to say beside the start.
            result["passed"] = started.passed
        if agent.status == "blocked":
            result["waiting"] = agent.detail or f"waiting for input on {self.label}"
            self.log.print(
                f"[yellow]started[/yellow] @{handle} ({known.name}) in {room} → {started.ref}, "
                "waiting for input there"
            )
        else:
            self.log.print(
                f"[green]started[/green] @{handle} ({known.name}) in {room} → {started.ref}"
            )
        return result

    def _start_failed(self, e: HostError, known: agents.AgentKind, handle: str) -> JobError:
        """A start that didn't come up, said as what happened and what to do next.

        Nothing looks for a CLI before starting it: herdr types its command in
        the pane's shell, which finds what a new terminal window would. One the
        shell had no command for (``e.missing``) is said as not installed, and
        pointed at the docs section on it.

        What the host said stays in the result's ``detail`` and in the log, for
        whoever is debugging; the sentence is for the person who asked.
        """
        from mycelium.integrations.herdr import AgentExitedError, AgentNotReadyError
        from mycelium.integrations.herdr.starting import SHELL_WAIT_S

        name = known.name
        where = (
            f"It's still open in herdr (pane {e.ref})" if e.ref else "Its terminal is still open"
        )
        # Why, in one word the app picks its guidance by: the shell never got to
        # a prompt, the agent CLI ran but is showing something of its own, or
        # the host refused for a reason of its own.
        if e.step == STEP_SHELL:
            why = "shell"
            message = (
                f"{name} couldn't start on {self.label}: the terminal opened for @{handle} "
                f"didn't reach a shell prompt within {SHELL_WAIT_S:.0f} seconds. {where}. "
                f"When it shows a prompt, start @{handle} again: it goes back to that terminal."
            )
        elif e.step == STEP_AGENT and e.missing:
            why = "missing"
            command = known.binaries[0] if known.binaries else known.id
            message = (
                f"{name} isn't installed on {self.label}. Install it, then open a new "
                f"terminal window there and run `{command}`. When it runs there, add "
                f"@{handle} again. See {MISSING_CLI_DOC}"
            )
        elif e.step == STEP_AGENT and isinstance(e.__cause__, AgentExitedError):
            # What it printed on the way out is on its screen, which stays on
            # this machine: the app shows it there, and anyone else is told
            # where to look.
            why = "exited"
            message = (
                f"{name} exited before it started on {self.label}. {where}, showing "
                f"what {name} printed: fix that, then start @{handle} again."
            )
        elif e.step == STEP_AGENT and isinstance(e.__cause__, AgentNotReadyError):
            why = "cli"
            message = (
                f"{name} didn't finish starting on {self.label}. Often it's waiting for an "
                f"update, a sign-in or a first-run question. {where}: answer what it shows "
                f"there, then start @{handle} again."
            )
        else:
            why = "host"
            message = f"{self.host.name} couldn't start {name} on {self.label}: {e}."
            if e.ref:
                message += f" {where}, and starting @{handle} again tries in it once more."
        result = {
            "step": e.step,
            "why": why,
            "pane": e.ref,
            "detail": str(e),
        }
        return JobError(message, result={k: v for k, v in result.items() if v})

    def _kind_of(self, agent: Tracked) -> str:
        known = agents.by_id(agent.framework)
        return (known.herdr_kind if known else None) or agent.framework

    def _at_first_run(self, agent: Tracked) -> str | None:
        """What a not-yet-introduced ``agent`` waits on at its CLI's first-run screen.

        A screen like Codex's welcome reads as idle to herdr, so an introduction
        handed over there would be lost. Only looked for while the introduction
        is still held: one handed over means the agent was past it.
        """
        if agent.intro is None:
            return None
        passed: list[str] = []
        waiting = self.host.first_run(agent.pane, self._kind_of(agent), passed)
        self._said_passed(agent, passed)
        return waiting

    def _said_passed(self, agent: Tracked, passed: list[str]) -> None:
        """Say in the runner's log what was answered for the person on the way."""
        for done in passed:
            log.info("@%s: %s (%s)", agent.handle, done, agent.cwd)
            self.log.print(f"[green]{done}[/green] for @{agent.handle}: {agent.cwd}")

    def _mark_waiting(self, agent: Tracked, what: str | None = None) -> None:
        """Say ``agent`` is waiting for input, on which machine, and for how long once that's long.

        ``what`` is what it waits on, when that's known (a first-run screen).
        """
        if agent.waiting_since is None or (
            what and not (agent.waiting_note or "").startswith(what)
        ):
            agent.waiting_since = agent.waiting_since or _now()
            hint = self.host.blocker(agent.pane, self._kind_of(agent))
            agent.waiting_note = "\n".join(p for p in (what, hint) if p) or None
        waited = datetime.now(UTC) - datetime.fromisoformat(agent.waiting_since)
        line = f"waiting for input on {self.label}"
        if waited >= WAITING_LONG:
            line += f" for {int(waited.total_seconds() // 60)} min"
        agent.status = "blocked"
        agent.detail = f"{line}\n{agent.waiting_note}" if agent.waiting_note else line

    def _hand_intro(self, agent: Tracked) -> None:
        """Give an agent that came up waiting the introduction it was kept from."""
        if agent.intro is None:
            return
        try:
            self.host.wake(agent.pane, agent.intro)
        except HostError as e:
            log.warning("@%s: couldn't hand over its introduction yet: %s", agent.handle, e)
            return
        log.info("@%s: answered; handed its introduction -> %s", agent.handle, agent.pane)
        self.log.print(f"[green]introduced[/green] @{agent.handle} → {agent.pane}")
        agent.intro = None

    def _running_in(self, pane: str) -> dict[str, Any]:
        """The agent herdr has running in ``pane``, or why there isn't one."""
        if not self.herdr:
            raise JobError(f"herdr isn't running on {self.label}. Start it, then try again.")
        running = self.bridge.get_agent(pane)
        if running is None:
            raise JobError(f"No agent is running in pane {pane} on {self.label} any more.")
        return running

    def adopt(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Make an agent already running in a herdr pane ``@handle`` in ``room``, and introduce it.

        Nothing is started: the pane is mapped to the handle (not ``managed``,
        so closing it doesn't take the member out of the room), and its
        introduction is typed in once it's idle. The mapping alone is what the
        runner's sync pass reads for presence and wakes. Its workspace is not
        bound to the room: binding one enrolls every agent running in it, and
        the person chose this one.
        """
        room, handle, pane = str(spec["room"]), str(spec["handle"]), str(spec["pane"])
        key = f"{room}/{handle}"
        with self._lock:
            tracked = self.state.agents.get(key)
            if tracked is not None and tracked.live and tracked.pane == pane:
                return {"pane": pane, "already": True}
        running = self._running_in(pane)
        taken = next((m for m in self.bridge.registry.all() if m.pane == pane), None)
        if taken is not None and (taken.room, taken.handle) != (room, handle):
            raise JobError(f"Pane {pane} is already @{taken.handle} in {taken.room}.")
        kind = str(running.get("agent") or spec.get("framework") or "") or None
        cwd = running.get("foreground_cwd") or running.get("cwd") or spec.get("cwd")
        self.bridge.registry.set(
            HerdrPaneMapping(
                room=room,
                handle=handle,
                pane=pane,
                kind=kind,
                cwd=cwd,
                session=session_of(running),
            )
        )
        # herdr shows it by its handle in this room, as every agent the runner
        # starts; only a label, so one herdr won't take is left as it was.
        try:
            self.bridge.rename_agent(pane, herdr_name(room, handle))
        except HerdrError as e:
            log.info("adopt %s: couldn't name it in herdr: %s", pane, e)
        workspace = str(running.get("workspace_id") or "") or None
        try:
            agent = Tracked(
                handle=handle,
                room=room,
                framework=kind or "claude",
                pane=pane,
                cwd=cwd,
                started_at=_now(),
                status=_ADOPTED_STATUS.get(str(running.get("agent_status") or ""), "running"),
                workspace=workspace,
                intro=intro_prompt(room, handle, has_notes=self.has_notes(room, handle)),
                adopted=True,
            )
            if agent.status == "blocked":
                self._mark_waiting(agent)
            elif agent.status == "idle" and (held := self._at_first_run(agent)):
                self._mark_waiting(agent, held)
            elif agent.status == "idle":
                self._hand_intro(agent)
            with self._lock:
                self.state.agents[key] = agent
                self.state.save(self._state_path)
        except Exception as e:
            # A failed adopt makes the hub take the member back, so let go of the pane too.
            self.bridge.registry.remove(room, handle)
            with self._lock:
                self.state.agents.pop(key, None)
            raise JobError(f"Couldn't bring in the agent in pane {pane}: {e}") from e
        self.log.print(f"[green]adopted[/green] {pane} as @{handle} in {room}")
        result: dict[str, Any] = {"pane": pane, "introduced": agent.intro is None}
        if workspace:
            result["workspace"] = workspace
        return result

    def stop_agent(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Stop an agent: end its process to free its memory, keeping its pane
        and conversation for a start, or with ``close``, close its pane too.

        A hub that predates the difference sends no ``close``, and meant the
        stop that closes the pane.
        """
        if spec.get("close", True):
            return self._close_agent(spec)
        return self._end_agent(str(spec["room"]), str(spec["handle"]))

    def _end_agent(self, room: str, handle: str) -> dict[str, Any]:
        """End what runs in the agent's pane, leaving the pane and its shell.

        The agent's conversation is its CLI's own session, kept on disk, so a
        start (a ``restart``) brings it back in it, in this same pane. Its
        mapping is left as it was: a pane still open retires nobody.
        """
        host, pane, kind = self._running(room, handle)
        before = self._usage_by_pane.get(pane, {}).get("ram_mb")
        try:
            host.interrupt(pane, kind)
        except HostError as e:
            log.info("stop @%s: couldn't interrupt %s first: %s", handle, pane, e)
        try:
            ended = end_foreground(self.bridge.process_info(pane))
        except HerdrError as e:
            raise JobError(f"herdr couldn't say what runs in @{handle}'s pane {pane}: {e}") from e
        with self._lock:
            agent = self.state.agents.get(f"{room}/{handle}")
            if agent is not None:
                agent.status = "stopped"
                # Stopped where it ran, which is still open: started there
                # again, it is this agent running again.
                agent.exited = True
                agent.detail = "stopped to free its memory; start it to bring it back"
                agent.stopped_at = _now()
                self.state.save(self._state_path)
        self._usage_by_pane.pop(pane, None)
        self.log.print(
            f"[yellow]stopped[/yellow] @{handle} in {room} ({pane} kept open"
            f"{f', {before} MB freed' if before else ''})"
        )
        return {"pane": pane, "ended": len(ended), "freed_mb": before, "kept_pane": True}

    def _close_agent(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Stop an agent and close its pane."""
        key = f"{spec['room']}/{spec['handle']}"
        with self._lock:
            agent = self.state.agents.get(key)
            if agent is None:
                return self._stop_mapped(str(spec["room"]), str(spec["handle"]))
            if agent.adopted:
                # It was running before it joined: let go of it, never close its pane.
                self.host.gone(agent)
            else:
                self.host.stop(agent)
            agent.status = "stopped"
            agent.exited = False
            agent.detail = "stopped from the app"
            agent.stopped_at = _now()
            self.host.release(self.state)
            self.state.save(self._state_path)
        self.log.print(f"[yellow]stopped[/yellow] @{agent.handle} in {agent.room}")
        return {"pane": agent.pane}

    def _stop_mapped(self, room: str, handle: str) -> dict[str, Any]:
        """Stop an agent bound to a room here that this runner didn't start.

        Its turn is interrupted, then its pane closed. The mapping stays, no
        longer ``managed``: a managed member whose pane closes is retired from
        the room by the sync pass, and a stop is not a removal, so it stays a
        member that can be restarted.
        """
        mapping = self.bridge.registry.get(room, handle)
        if mapping is None:
            raise JobError(f"Nothing on {self.label} is running @{handle} in {room}.")
        host = self.host if isinstance(self.host, HerdrHost) else HerdrHost(self.bridge)
        try:
            host.interrupt(mapping.pane, mapping.kind)
        except HostError as e:
            log.info("stop @%s: couldn't interrupt %s first: %s", handle, mapping.pane, e)
        if mapping.managed:
            self.bridge.registry.set(replace(mapping, managed=False))
        try:
            self.bridge.close_pane(mapping.pane)
        except HerdrError as e:
            raise JobError(f"herdr couldn't close @{handle}'s pane {mapping.pane}: {e}") from e
        self.log.print(f"[yellow]stopped[/yellow] @{handle} in {room} ({mapping.pane})")
        return {"pane": mapping.pane}

    def _running(self, room: str, handle: str) -> tuple[AgentHost, str, str | None]:
        """The host, ref and kind of ``handle`` in ``room`` running on this machine.

        One this runner started is on its own host; any other agent bound to a
        room here is in a herdr pane (``mycelium machine`` lists them).
        """
        tracked = self.state.agents.get(f"{room}/{handle}")
        if tracked is not None and tracked.live:
            return self.host, tracked.pane, tracked.framework
        mapping = self.bridge.registry.get(room, handle)
        if mapping is None:
            raise JobError(f"Nothing on {self.label} is running @{handle} in {room}.")
        host = self.host if isinstance(self.host, HerdrHost) else HerdrHost(self.bridge)
        return host, mapping.pane, mapping.kind

    def interrupt_agent(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Stop an agent mid-turn with its CLI's own key, keeping its session.

        For an ``@!`` mention. Only a working agent is sent the key; what it is
        told is the wake the hub queued, which the sync pass delivers once it is
        idle.
        """
        room, handle = str(spec["room"]), str(spec["handle"])
        host, ref, kind = self._running(room, handle)
        try:
            sent = host.interrupt(ref, kind)
        except HostError as e:
            raise JobError(str(e)) from e
        said = "interrupted" if sent else "left alone (not working)"
        self.log.print(f"[yellow]{said}[/yellow] @{handle} in {room}")
        return {"pane": ref, "interrupted": sent}

    def pause_agent(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Stop a working agent's turn and tell it this is a pause, not a correction.

        The hub already holds its wakes. A working agent is sent its CLI's own
        key, then, once it has settled, the pause message: without it a bare
        interrupt reads as "the person stopped me", and the agent waits for a
        person rather than for the resume. An idle agent has no turn to stop and
        is told nothing, since typing into an idle pane could land in what a
        person was writing there; its next wake is the resume.
        """
        room, handle = str(spec["room"]), str(spec["handle"])
        by = str(spec.get("by") or "") or "its owner"
        host, ref, kind = self._running(room, handle)
        try:
            sent = host.interrupt(ref, kind)
        except HostError as e:
            raise JobError(str(e)) from e
        told = False
        if sent and self._settled(host, ref):
            try:
                host.wake(ref, pause_prompt(by.lstrip("@"), room))
                told = True
            except HostError as e:
                log.warning("pause @%s: couldn't tell it in %s: %s", handle, ref, e)
        said = "paused" if sent else "paused (it was idle)"
        self.log.print(f"[yellow]{said}[/yellow] @{handle} in {room}")
        return {"pane": ref, "interrupted": sent, "told": told}

    def _settled(self, host: AgentHost, ref: str) -> bool:
        """Wait, up to :data:`PAUSE_SETTLE_S`, for an interrupted agent to stop working."""
        deadline = time.monotonic() + PAUSE_SETTLE_S
        while time.monotonic() < deadline:
            statuses = host.statuses() or {}
            status = statuses.get(ref, ("gone", None))[0]
            if status != "working":
                return status in {"idle", "running"}
            time.sleep(PAUSE_POLL_S)
        return False

    def pair(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Pair the device a ``pair`` job carries, if it proves it has a live code from here."""
        try:
            made = pairing.redeem(spec, base=self._pairings_base)
        except pairing.PairingError as e:
            raise JobError(str(e)) from e
        log.info("paired with '%s' (key %s)", made.name, made.key)
        self.log.print(
            f"[green]paired[/green] with '{made.name}' (key {pairing.fingerprint(made.key)})"
        )
        return {"label": self.label, **made.wire()}

    # ── pairings ─────────────────────────────────────────────────────────────

    def paired(self, job: dict[str, Any]) -> tuple[pairing.Pairing | None, str | None]:
        """The pairing ``job`` may start under without asking, or why its signature isn't enough.

        ``(None, None)`` for a job nobody signed. A job this machine couldn't
        do anyway raises ``JobError``, as asking about it would.
        """
        if job.get("signature") is None:
            return None, None
        try:
            paired, fields = pairing.signed(job, runner=self.id, base=self._pairings_base)
            self._within(paired, job, fields)
        except pairing.Refused as e:
            return None, str(e)
        return paired, None

    def _signed_folder(self, cwd: Any) -> Path:
        try:
            return self.folder(cwd)
        except JobError as e:
            raise pairing.Refused("the signed request doesn't match the job") from e

    def _cli_of(self, kind: str | None) -> str | None:
        """The framework id for a herdr kind, which is how a pairing names an agent CLI."""
        return next((k.id for k in agents.KNOWN if kind and k.herdr_kind == kind), kind)

    def _within(self, paired: pairing.Pairing, job: dict[str, Any], fields: dict[str, Any]) -> None:
        """Refuse unless ``fields`` are ``job``'s and the pairing covers them."""
        kind, spec = job.get("kind"), job.get("spec") or {}
        if kind == "adopt":
            # Nothing here checks its pane or handle: always ask.
            raise pairing.Refused("bringing in a running agent is always asked")
        different = pairing.Refused("the signed request doesn't match the job")
        if kind == "restart":
            agents = [
                {"handle": str(a.get("handle") or "").lower(), "room": a.get("room")}
                for a in spec.get("agents") or []
            ]
            signed_agents = [
                {"handle": str(a.get("handle") or "").lower(), "room": a.get("room")}
                for a in fields.get("agents") or []
                if isinstance(a, dict)
            ]
            if bool(fields.get("all")) != bool(spec.get("all")) or signed_agents != agents:
                raise different
            for agent in self._restartable(spec):
                if not paired.covers_cli(self._cli_of(agent.kind)):
                    raise pairing.Refused(
                        "@" + agent.handle + "'s agent CLI is outside what this pairing allows"
                    )
                if not paired.covers_folder(Path(agent.folder or "/").expanduser().resolve()):
                    raise pairing.Refused(
                        "@" + agent.handle + " works outside the folders this pairing allows"
                    )
            return
        same = {
            "launch": ("room", "handle", "framework"),
            "resume": ("room", "handle", "framework", "session"),
        }.get(str(kind), ("room", "task", "framework"))
        if any(str(fields.get(k)) != str(spec.get(k)) for k in same):
            raise different
        if bool(fields.get("worktree")) != bool(spec.get("worktree")):
            raise different
        cwd = self.folder(spec.get("cwd"))
        if self._signed_folder(fields.get("cwd")) != cwd:
            raise different
        if not paired.covers_cli(str(spec.get("framework"))):
            raise pairing.Refused("its agent CLI is outside what this pairing allows")
        if not paired.covers_folder(cwd):
            raise pairing.Refused(f"{_tilde(cwd)} is outside the folders this pairing allows")

    # ── jobs ─────────────────────────────────────────────────────────────────

    def do(self, job: dict[str, Any]) -> dict[str, Any]:
        kind, spec = job.get("kind"), job.get("spec") or {}
        if kind == "launch":
            return self.launch(spec, job_id=str(job["id"]) if job.get("id") else None)
        if kind == "resume":
            return self.resume(spec, job_id=str(job["id"]) if job.get("id") else None)
        if kind == "adopt":
            return self.adopt(spec)
        if kind == "stop":
            return self.stop_agent(spec)
        if kind == "interrupt":
            return self.interrupt_agent(spec)
        if kind == "pause":
            return self.pause_agent(spec)
        if kind == "scan":
            found = self.scan()
            return {"installed": [f.id for f in found if f.installed]}
        if kind == "restart":
            return self.restart_agents(spec)
        if kind == "rename":
            return self.rename_agent(spec, job_id=str(job["id"]) if job.get("id") else None)
        if kind == "pair":
            return self.pair(spec)
        raise JobError(f"this runner doesn't know how to do '{kind}'; update mycelium here.")

    def question(self, job: dict[str, Any]) -> dict[str, Any]:
        """What the person here is asked before ``job`` runs, checked against this machine first.

        A job this machine couldn't do anyway fails with ``JobError`` without
        asking anyone. Who asked is what the hub says, which it can't prove;
        the question says so.
        """
        kind, spec = job.get("kind"), job.get("spec") or {}
        hub = urlparse(self.config.server.api_url).netloc or self.config.server.api_url
        asked_by = job.get("created_by")
        if kind == "rename":
            agent = self._renamable(spec)
            old, new = agent.handle, str(spec.get("to"))
            running = agent.state not in ("stopped", "gone")
            kept = (
                "in its own session, keeping its conversation, and is told its new name"
                if this_machine.resumes(agent)
                else "in a new session, so it doesn't keep its conversation, and catches up "
                "from the room"
            )
            return {
                "kind": kind,
                "title": f"Restart @{old} as @{new} on {self.label}?",
                "message": (
                    f"@{old} was renamed @{new} in {agent.room}. "
                    + ("Its pane closes, ending what it's doing, and " if running else "")
                    + f"{agent.kind} starts again in {_tilde(Path(str(agent.folder)))} as @{new}, "
                    f"{kept}.\n\n"
                    f"Asked for by {'@' + asked_by if asked_by else 'someone'} on {hub}."
                ),
                "hub": hub,
                "asked_by": asked_by,
            }
        if kind == "restart":
            agents = self._restartable(spec)
            lines = "\n".join(this_machine.restart_command(a) for a in agents)
            n = len(agents)
            # Said first and plainly when a conversation won't be kept.
            lost = [a for a in agents if not this_machine.resumes(a)]
            if not lost:
                kept = (
                    "It comes back in its own session and keeps its conversation:"
                    if n == 1
                    else "Each comes back in its own session and keeps its conversation:"
                )
            elif n == 1:
                kept = (
                    "It comes back in a new session, so its conversation won't be kept. "
                    "It catches up from the room:"
                )
            elif len(lost) == n:
                kept = (
                    "Each comes back in a new session, so their conversations won't be kept. "
                    "They catch up from the room:"
                )
            else:
                names = [f"@{a.handle}" for a in lost]
                who = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
                kept = (
                    f"{who} comes back in a new session and won't keep its conversation; "
                    "the rest keep theirs:"
                    if len(lost) == 1
                    else f"{who} come back in new sessions and won't keep their conversations; "
                    "the rest keep theirs:"
                )
            return {
                "kind": kind,
                "title": f"Restart {n} agent{'s' if n != 1 else ''} on {self.label}?",
                "message": (
                    f"{kept}\n{lines}\n\n"
                    f"Asked for by {'@' + asked_by if asked_by else 'someone'} on {hub}."
                ),
                "hub": hub,
                "asked_by": asked_by,
            }
        if kind == "adopt":
            room, handle, pane = (
                str(spec.get("room")),
                str(spec.get("handle")),
                str(spec.get("pane")),
            )
            running = self._running_in(pane)
            name = of_kind(running.get("agent") or spec.get("framework")).name or "agent"
            folder = running.get("foreground_cwd") or running.get("cwd")
            return {
                "kind": kind,
                "title": f"Bring the {name} in pane {pane} into {room} as @{handle}?",
                "message": (
                    f"It's already running on {self.label}"
                    + (f", in {_tilde(Path(folder))}" if folder else "")
                    + f". Mycelium would make that pane @{handle} in {room}, and type a short "
                    "introduction into it once it's idle.\n\n"
                    f"Room {room} on {hub}. Asked for by "
                    f"{'@' + asked_by if asked_by else 'someone on that hub'}."
                ),
                "hub": hub,
                "asked_by": asked_by,
            }
        known = self.framework(str(spec.get("framework")))
        cwd = self.folder(spec.get("cwd"))
        room = str(spec.get("room"))
        where = f"Room {room} on {hub}. Asked for by {'@' + asked_by if asked_by else 'someone on that hub'}."
        if kind == "resume":
            # Asked only once this machine could do it: its CLI, host and listing.
            known, cwd, session = self.resumable(spec)
            handle = str(spec.get("handle"))
            title = f"Bring an earlier {known.name} session into {room} as @{handle}?"
            message = (
                f"Its session {session[:8]} in {_tilde(cwd)} would start again where it left "
                f"off, as @{handle}, keeping its conversation. Mycelium would tell it which "
                f"room it's in.\n\n{where}"
            )
            if notes := self.notes(room, handle):
                message += f"\n\nIts instructions:\n{_clip(notes, NOTES_PREVIEW)}"
        else:
            handle = str(spec.get("handle"))
            title = f"Start @{handle} on {self.label}?"
            message = f"{known.name} would start as @{handle}, working in {_tilde(cwd)}.\n\n{where}"
            if notes := self.notes(room, handle):
                message += f"\n\nIts instructions:\n{_clip(notes, NOTES_PREVIEW)}"
        return {"kind": kind, "title": title, "message": message, "hub": hub, "asked_by": asked_by}

    def take(self, job: dict[str, Any]) -> None:
        """Do one job and report it; a job that fails says why rather than raising.

        A job that starts something waits for a yes here, on its own thread,
        so a stop or a scan isn't held up behind a question nobody has seen.
        """
        job_id = str(job["id"])
        said = {k: v for k, v in (job.get("spec") or {}).items() if k != "proof"}
        spec = json.dumps(said)
        log.info("job %s %s from %s: %s", job_id, job.get("kind"), job.get("created_by"), spec)
        self.log.print(f"[dim]job {job_id}: {job.get('kind')} {spec}[/dim]")
        if job.get("kind") in ASK_FIRST and not self.trust_hub:
            threading.Thread(
                target=self._take_once_approved,
                args=(job,),
                name=f"runner-job-{job_id}",
                daemon=True,
            ).start()
            return
        if job.get("kind") == "pause":
            # It waits for the agent to settle, and "pause my agents" sends several.
            threading.Thread(
                target=self._do_and_report, args=(job,), name=f"runner-job-{job_id}", daemon=True
            ).start()
            return
        self._do_and_report(job)

    def _take_once_approved(self, job: dict[str, Any]) -> None:
        job_id = str(job["id"])
        try:
            paired, refused = self.paired(job)
            if paired is not None:
                log.info(
                    "job %s %s: signed by '%s' (key %s), started without asking",
                    job_id,
                    job.get("kind"),
                    paired.name,
                    paired.key,
                )
                self.log.print(f"[dim]job {job_id}: signed by '{paired.name}', paired here[/dim]")
                self._do_and_report(job, {"name": paired.name, "accepted": True})
                return
            question = self.question(job)
            if refused is not None:
                log.info("job %s: a signature didn't start it: %s", job_id, refused)
                question["message"] += (
                    f"\n\nSigned by a paired computer, but needs approval: {refused}."
                )
                question["pairing_refused"] = refused
            request = approvals.ask(job_id, question, base=self._requests_base)
        except (JobError, approvals.ApprovalError) as e:
            log.warning("job %s %s failed before asking: %s", job_id, job.get("kind"), e)
            self._report(job_id, "failed", None, str(e))
            self.log.print(f"[red]job {job_id} failed:[/red] {e}")
            return
        log.info("job %s: asked here: %s", job_id, request["title"])
        asked = time.monotonic()
        refusal = request.get("pairing_refused")
        self._report(
            job_id,
            "waiting",
            None,
            None,
            {"accepted": False, "reason": refusal} if refusal else None,
        )
        self.log.print(
            f"\n[bold]{request['title']}[/bold]\n{request['message']}\n"
            f"Start it: [cyan]mycelium runner approve {job_id}[/cyan]  "
            f"Decline: [cyan]mycelium runner decline {job_id}[/cyan]\n"
        )
        if self.on_request is not None:
            try:
                self.on_request(request)
            except Exception as e:  # noqa: BLE001 - the terminal still has the question
                self.log.print(f"[dim]couldn't show the question: {e}[/dim]")
        answer = approvals.wait(job_id, self._stop, base=self._requests_base)
        approvals.forget(job_id, base=self._requests_base)
        said = "yes" if answer is True else "no" if answer is False else "no answer"
        log.info("job %s: answered %s after %ds", job_id, said, ms(asked) // 1000)
        if answer is True:
            self._do_and_report(job)
            return
        if answer is False:
            error = f"Declined on {self.label}."
        elif self._stop.is_set():
            error = f"The runner on {self.label} stopped before anyone answered."
        else:
            error = f"Nobody on {self.label} answered in time."
        self._report(job_id, "failed", None, error)
        self.log.print(f"[yellow]job {job_id}:[/yellow] {error}")

    def _do_and_report(self, job: dict[str, Any], paired: dict[str, Any] | None = None) -> None:
        job_id, kind = str(job["id"]), job.get("kind")
        started = time.monotonic()
        try:
            with self._panes:
                result = self.do(job)
        except JobError as e:
            detail = (e.result or {}).get("detail")
            log.warning(
                "job %s %s failed %dms: %s%s",
                job_id,
                kind,
                ms(started),
                e,
                f" ({detail})" if detail else "",
            )
            self._report(job_id, "failed", e.result, str(e), paired)
            self.log.print(f"[red]job {job_id} failed:[/red] {e}")
        except Exception as e:  # noqa: BLE001 - a job must always be reported
            log.exception("job %s %s failed %dms", job_id, kind, ms(started))
            self._report(job_id, "failed", None, f"the runner hit an error: {e}", paired)
            self.log.print(f"[red]job {job_id} failed:[/red] {e!r}")
        else:
            log.info("job %s %s done %dms: %s", job_id, kind, ms(started), json.dumps(result))
            self._report(job_id, "done", result, None, paired)
        self.hello()

    def poll_once(self) -> bool:
        """One long-poll; ``False`` when the hub could not be reached or forgot this runner."""
        try:
            with self._hub(timeout=POLL_S + 15) as client:
                # Unparsed: the hub hands a job out when it's polled, so a job
                # this runner's model can't read must still reach ``take``, which
                # refuses a kind it doesn't know in words, rather than be lost.
                resp = sent_unparsed(next_job_api, client, self.id, timeout=POLL_S)
        except httpx.HTTPError:
            return False
        if resp.status_code == 404:  # noqa: PLR2004
            # The hub restarted, or dropped this runner: say hello again.
            return self.hello()
        if resp.status_code == 204 or not resp.content:  # noqa: PLR2004
            return True
        if resp.status_code >= 400:  # noqa: PLR2004
            return False
        try:
            job = resp.json()
        except ValueError:
            log.warning(
                "a job from the hub wasn't JSON, so it couldn't be taken: %.200s", resp.text
            )
            return True
        self.take(job)
        return True

    def _hub(self, *, timeout: float) -> Client:
        """The typed client to the hub, as this machine's owner. A status the
        route doesn't declare comes back as the response, not raised."""
        return typed_client(self.config, timeout=timeout, raise_on_unexpected_status=False)

    # ── loops ────────────────────────────────────────────────────────────────

    def _heartbeat_loop(self) -> None:
        while not self._stop.wait(HEARTBEAT_S):
            try:
                self.hello()
            except Exception as e:  # noqa: BLE001 - nothing may end the heartbeat
                log.exception("heartbeat failed, trying again next beat: %s", e)

    def _sync_loop(self) -> None:
        while not self._stop.wait(SYNC_S):
            if not self.herdr and not self._host_came_back():
                continue
            self.sync_pass()

    def _host_came_back(self) -> bool:
        """Whether a host that was down at the last scan answers now. When it
        does, the runner scans again (what it can start depends on the host)
        and tells the hub, so a host that starts after the runner is synced."""
        try:
            if not self.host.available():
                return False
            self.scan()
        except Exception as e:  # noqa: BLE001 - checked again on the next pass
            log.debug("checking %s again failed: %s", self.host.name, e)
            return False
        if not self.herdr:
            return False
        log.info("host %s is up again; syncing", self.host.name)
        self.log.print(f"[dim]{self.host.name} is up again; syncing[/dim]")
        self.hello()
        return True

    def sync_pass(self) -> None:
        """One pass, timed from before it waits on a job's panes, so a wait counts too."""
        self._passes += 1
        number, started = self._passes, time.monotonic()
        self._pass = (number, started)
        try:
            with self._panes:
                self._sync_once()
        finally:
            self._pass = None
            self.last_pass_at, self.last_pass_ms = _now(), ms(started)
            if self._stuck_pass == number:
                log.warning("sync pass finished after %dms; wakes go out again", ms(started))

    def _sync_once(self) -> None:
        from mycelium.commands.herdr import BindingSyncError

        try:
            self.host.sync(self.config, self.state, self.log)
        except BindingSyncError as e:
            # The pass ran; only these bindings didn't. Each is logged as it fails.
            self.sync_error = str(e)
            self.failing_bindings = e.failed
        except Exception as e:  # noqa: BLE001 - a missed pass is retried on the next
            self.sync_error = str(e)
            self.failing_bindings = {}
            failing(log, f"{self.host.name} sync", f"{self.host.name} sync failed: {e!r}")
            self.log.print(f"[dim]{self.host.name} sync: {e}[/dim]")
        else:
            self.sync_error = None
            self.failing_bindings = {}
            recovered(log, f"{self.host.name} sync")

    def sync_health(self) -> dict[str, Any]:
        """How the sync pass is doing, sent with every heartbeat."""
        running = self._pass
        return {
            "last_pass_at": self.last_pass_at,
            "last_pass_ms": self.last_pass_ms,
            "running_s": round(time.monotonic() - running[1], 1) if running else None,
            "stall_s": SYNC_STALL_S,
            "error": self.sync_error,
            "bindings": [
                {"workspace": ws, "room": room, "error": err}
                for ws, (room, err) in self.failing_bindings.items()
            ],
        }

    def watch(self) -> None:
        """Log a sync pass that has run past ``SYNC_STALL_S``, once, with every thread's stack."""
        running = self._pass
        if running is None or self._stuck_pass == running[0]:
            return
        took = time.monotonic() - running[1]
        if took < SYNC_STALL_S:
            return
        self._stuck_pass = running[0]
        log.error(
            "sync pass stuck for %ds; no wakes go out until it ends. Every thread:\n%s",
            took,
            _stacks(),
        )

    def keep_credentials(self, *, now: float | None = None) -> None:
        """Give every agent running in herdr here a token of its own, and keep it fresh.

        An agent reads the token from the file its pane's agent names
        (``caller.pane_token``), so one started before agents were given
        tokens, or one herdr restored without its environment, has one after
        this runs, with no restart. A token is renewed a week before it
        expires. The hub gives one only to whoever owns the agent, so another
        person's agent here, or a hub with sign-in off, is asked again an
        hour later rather than every minute. A computer that isn't signed in
        is asked every round, so signing in is all it takes.

        What it learns is each agent's verdict (:attr:`can_reply`), sent with
        every heartbeat so the room shows an agent that can't reply and why. A
        token is checked with the hub when it's issued or renewed, and hourly,
        so one the hub stopped accepting is found too.
        """
        if self.host.name != "herdr" or not self.herdr:
            return
        now = time.time() if now is None else now
        try:
            live = {str(a["pane_id"]) for a in self.bridge.list_agents() if a.get("pane_id")}
        except HerdrError:
            return
        here = {(m.room, m.handle) for m in self.bridge.registry.all() if m.pane in live}
        # An agent whose pane closed has nothing to say about replying.
        for gone in set(self.can_reply) - here:
            del self.can_reply[gone]
        for room, handle in sorted(here):
            key = (room, handle)
            path = member_token_path(room, handle)
            left = _token_left(path, now)
            if left > RENEW_BEFORE_S:
                if now - self._checked.get(key, 0.0) >= NO_TOKEN_RETRY_S:
                    self._check_token(key, path, now)
                continue
            if self._no_token.get(key, 0.0) > now:
                continue
            try:
                got = agent_credentials.issue_member_token(self.config, room, handle)
            except MemberTokenRefused as e:
                log.info("no token for @%s in %s: %s", handle, room, e.reason())
                if left <= 0:
                    # A renewal refused while its token still has days left
                    # changes nothing yet: that token still works.
                    self.can_reply[key] = (False, self._cant_reply(e))
                if e.signed_out:
                    # This computer isn't signed in: asked again next round, so
                    # its agents have tokens a minute after `mycelium login`.
                    continue
                got = None
            if got is None:
                self._no_token[key] = now + NO_TOKEN_RETRY_S
                # With sign-in off there's no token to run out, and nothing to say.
                if path.exists() and left <= 0 and key not in self.can_reply:
                    self.can_reply[key] = (
                        False,
                        f"Its token ran out and couldn't be renewed ({self.label}).",
                    )
                continue
            self._no_token.pop(key, None)
            log.info("gave @%s in %s a token of its own", handle, room)
            self._check_token(key, got, now)

    def _cant_reply(self, refused: MemberTokenRefused) -> str:
        if refused.signed_out:
            return f"This computer isn't signed in to the hub ({self.label})."
        return f"The hub won't give it a token for whoever {self.label} is signed in as."

    def _check_token(self, key: tuple[str, str], path: Path, now: float) -> None:
        """Ask the hub who the token at ``path`` is, as that token: it works for
        this agent, it's someone else's, or the hub refused it. A hub that can't
        be asked leaves the verdict alone."""
        try:
            token = path.read_text().strip()
            # As the agent, not this machine: its token replaces the owner's.
            as_agent = self._hub(timeout=10).with_headers({"Authorization": f"Bearer {token}"})
            with as_agent as client:
                resp = whoami_api.sync_detailed(client=client)
        except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
            return
        self._checked[key] = now
        if resp.status_code == 401:  # noqa: PLR2004
            self.can_reply[key] = (False, f"The hub refused its token ({self.label}).")
            return
        if not isinstance(resp.parsed, WhoamiRead):
            return
        said = resp.parsed.handle or ""
        handle = key[1]
        if said and said.lstrip("@").lower() != handle.lstrip("@").lower():
            # Every write would be refused as the wrong handle.
            self.can_reply[key] = (
                False,
                f"Its token is for @{said.lstrip('@')}, not @{handle} ({self.label}).",
            )
            return
        self.can_reply[key] = (True, None)

    def credentials_report(self) -> list[dict[str, Any]]:
        """Each agent's verdict, for the heartbeat."""
        return [
            {"room": room, "handle": handle, "can_reply": ok, "why": why}
            for (room, handle), (ok, why) in sorted(self.can_reply.items())
        ]

    def _credentials_loop(self) -> None:
        while True:
            try:
                self.keep_credentials()
            except Exception:  # noqa: BLE001 - the next round tries again
                log.exception("keeping agents' tokens failed")
            if self._stop.wait(CREDENTIALS_S):
                return

    def local_report(self) -> dict[str, Any]:
        """What the watchdog writes to ``sync.json`` (:func:`read_sync`): how the
        sync pass is doing, and whether the hub hears this runner, as the runner
        knows it. True whoever reads it, where the hub shows a runner only to
        its owner."""
        return {
            "pid": os.getpid(),
            "at": _now(),
            **self.sync_health(),
            "hub": {
                "url": self.config.server.api_url,
                "connected": self.connected,
                "signed_out": self.signed_out,
                "last_heartbeat_at": self.last_hello_at,
            },
        }

    def _watch_loop(self) -> None:
        while not self._stop.wait(WATCH_S):
            self.watch()
            try:
                self._sync_path.write_text(json.dumps(self.local_report()) + "\n")
            except OSError as e:
                failing(log, "sync.json", f"couldn't write {self._sync_path}: {e}")

    def _sessions_loop(self) -> None:
        """Keep each agent's session where the desktop app reads it, on this
        machine only (:mod:`mycelium.runner.sessions`)."""
        from mycelium.runner.sessions import SESSIONS_S, Follower

        follower = Follower(self.bridge)
        self._follower = follower
        while not self._stop.wait(SESSIONS_S):
            try:
                follower.tick()
            except Exception as e:  # noqa: BLE001 - the rendered view must never stop the runner
                failing(log, "sessions", f"couldn't follow the agents' sessions: {e}")

    def run(self) -> None:
        """Run until :meth:`stop`, registered as this machine's runner the whole time.

        The registration is what `mycelium machine`, `runner pair` and
        `herdr sync` read, so a runner counts as running however it was
        started, the desktop app's included.
        """
        register(self.started_by, self._state_path.parent)
        try:
            self._run()
        finally:
            unregister(self._state_path.parent)

    def _run(self) -> None:
        # Questions left by a runner that stopped are about jobs nobody is waiting on.
        approvals.forget_all(base=self._requests_base)
        self.scan()
        log.info(
            "runner %s %s on %s: host %s (%s), hub %s, roots %s",
            self.id,
            __version__,
            self.label,
            self.host.name,
            "up" if self.herdr else "down",
            self.config.server.api_url,
            ", ".join(str(r) for r in self.roots),
        )
        # Writing down how it's doing starts now, so a runner still trying to
        # reach the hub says so to `runner status` and doctor.
        threading.Thread(target=self._watch_loop, name="runner-watchdog", daemon=True).start()
        # The rendered view reads these files on this machine, hub or no hub.
        if self.host.name == "herdr":
            threading.Thread(
                target=self._sessions_loop, name="runner-sessions", daemon=True
            ).start()
        while not self.hello():
            self.log.print(
                f"[dim]hub not reachable at {self.config.server.api_url}; retrying…[/dim]"
            )
            if self._stop.wait(RETRY_S):
                return
        for name, loop in (
            ("runner-heartbeat", self._heartbeat_loop),
            ("runner-sync", self._sync_loop),
            ("runner-credentials", self._credentials_loop),
        ):
            threading.Thread(target=loop, name=name, daemon=True).start()
        while not self._stop.is_set():
            try:
                polled = self.poll_once()
            except Exception as e:  # noqa: BLE001 - one job it can't read must not end the runner
                log.exception("a job poll failed, polling again: %s", e)
                polled = False
            if not polled:
                self._stop.wait(RETRY_S)
        self.goodbye()
        log.info("runner %s stopped", self.id)

    def stop(self) -> None:
        self._stop.set()
