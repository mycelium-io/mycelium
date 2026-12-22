# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Thin, fail-soft wrapper over the ``herdr`` CLI + a durable pane registry.

The ``herdr`` CLI speaks JSON over a Unix socket; every control command returns
``{"id": ..., "result": {...}}`` on success, or a JSON error object on stderr
with a non-zero exit (status 1 = server error, 2 = CLI syntax error). This module
turns that surface into a few typed methods and keeps a
``mycelium handle -> herdr pane`` registry that survives agent restarts.

Design rules (mirrors the package docstring):

- **Fail-soft everywhere.** A missing binary / down server raises
  :class:`HerdrUnavailableError`; callers on the wake path catch it and fall back
  to the pure-CLI ``await``/``respond`` behavior. Never let a herdr hiccup break
  ``agent invoke``.
- **Interactive sessions only.** Agents started here (the runner, a restart)
  are interactive sessions in panes the user can watch and type into; they
  are driven by prompting the pane, never run one-shot.
- **The reply channel is the room.** We never read agent stdout — herdr can't
  scrape alt-screen TUIs anyway. We supply the *wake*; the agent ``respond``s
  through mycelium on its own.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from mycelium.filesystem import get_mycelium_dir
from mycelium.runner.log import ms, slow

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

#: herdr agent lifecycle states that mean "safe to wake now" — the agent is idle
#: and will observe a fresh lifecycle change. ``working``/``blocked`` are held
#: back to the durable cursor (see :meth:`HerdrBridge.wake`).
_WAKEABLE_STATES = frozenset({"idle", "done", "unknown"})

#: How much of a pane is read to tell a first-run screen, how many keys may be
#: pressed getting past them (a move and a confirm, with room for one a CLI
#: refuses as too soon after its question opened), and how long each gets.
FIRST_RUN_LINES = 30
FIRST_RUN_KEYS = 4
FIRST_RUN_SETTLE_S = 1.0

#: Where ``herdr agent start --help`` lists the kinds it can start.
_POSSIBLE_KINDS = re.compile(r"\[possible values:\s*([^\]]+)\]")

#: The oldest herdr Mycelium works with. 0.9.2 is where herdr learned to
#: restart each agent in its own session after its server restarts, which is
#: what keeps a room's agents alive across one; 0.9.3 fixes its key handling.
MIN_VERSION = "0.9.3"

#: How long a herdr call may take before it is given up on. One that waits on
#: an agent (``--timeout``) gets its own budget on top.
CALL_TIMEOUT_S = 30.0

#: herdr calls that fail or are slow, in the runner's log.
_log = logging.getLogger("mycelium.runner.herdr")

#: How many panes a tab holds before the next agent opens a new tab
#: (``herdr.panes_per_tab``): four is a 2x2 grid, each pane still readable.
PANES_PER_TAB = 4

#: A terminal cell is about twice as tall as it is wide, and an agent wants
#: width more than height, so a pane is split side by side only while it is
#: this many times wider than tall (in cells); otherwise one above the other.
_SPLIT_RIGHT_ASPECT = 2.5

#: herdr's integration for an agent kind, where the two names differ.
_INTEGRATION_FOR = {"agy": "antigravity-cli"}


def integration_for(kind: str) -> str:
    """The herdr integration that lets herdr restore an agent of ``kind``."""
    return _INTEGRATION_FOR.get(kind, kind)


def version_tuple(version: str | None) -> tuple[int, ...] | None:
    """``"0.9.3"`` (or ``"v0.9.3"``, ``"herdr 0.9.3"``) as ``(0, 9, 3)``; ``None`` if unreadable."""
    found = re.search(r"\d+(?:\.\d+)+", version or "")
    return tuple(int(p) for p in found.group(0).split(".")) if found else None


def too_old(version: str | None) -> bool:
    """Whether ``version`` is older than :data:`MIN_VERSION` (unknown is not too old)."""
    have, need = version_tuple(version), version_tuple(MIN_VERSION)
    return bool(have and need and have < need)


def config_path() -> Path:
    """Where herdr reads its settings: ``HERDR_CONFIG_PATH``, else ``~/.config/herdr/config.toml``."""
    override = os.environ.get("HERDR_CONFIG_PATH")
    return (
        Path(override).expanduser()
        if override
        else Path.home() / ".config" / "herdr" / "config.toml"
    )


FIRST_RUN_CONFIG = (
    "# Written by Mycelium when it set up herdr, which runs your agents' terminals.\n"
    "# herdr shows its first-run screens until this says false.\n"
    "onboarding = false\n"
)


def skip_first_run() -> bool:
    """Start herdr past its first-run screens when nobody has set herdr up yet.

    Someone who installed Mycelium has never seen herdr, and its onboarding
    screens stood in front of the agents' terminals. Only when there's no herdr
    config at all is one written; an existing one is the person's and is never
    changed. ``True`` when it wrote one.
    """
    path = config_path()
    if path.exists():
        return False
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(FIRST_RUN_CONFIG)
    except OSError as e:
        _log.warning("couldn't write herdr's settings at %s: %s", path, e)
        return False
    _log.info("wrote %s so herdr starts past its first-run screens", path)
    return True


class HerdrError(RuntimeError):
    """A herdr CLI call failed. Carries the CLI's error detail when available."""


class HerdrUnavailableError(HerdrError):
    """The herdr binary is missing or its server is unreachable.

    Distinct from :class:`HerdrError` so the wake path can treat "herdr isn't
    here" (fall back silently) differently from "herdr rejected the command"
    (worth surfacing).
    """


class ShellNotReadyError(HerdrError):
    """A new pane's shell never reached its prompt, so nothing could start in it.

    herdr starts an agent only in a pane sitting at a shell prompt, and a login
    shell with a heavy profile can take a while to get there.
    """


class AgentNotReadyError(HerdrError):
    """herdr started the agent CLI in its pane, but it never came up as an agent.

    Most often the CLI is showing something of its own first: an update, a
    sign-in or a first-run question, which the person at the machine answers.
    """


class AgentExitedError(HerdrError):
    """herdr started the agent CLI in its pane, and it exited before it came up.

    Its pane is back at the shell, showing whatever the CLI printed on the way
    out (a refused option, a bad config). Starting it again the same way would
    only exit again.
    """


#: herdr's word for an agent CLI that exited during its start.
EXITED_DURING_START = "exited before becoming interactive"

#: herdr's word for a pane with no shell prompt to start an agent at.
NOT_A_SHELL = "not an available shell"


@dataclass(frozen=True)
class HerdrPaneMapping:
    """A durable binding of a mycelium ``handle`` (in a ``room``) to a herdr pane.

    ``managed`` marks a binding the sync bridge created by reconciling a bound
    workspace (vs. a hand-run ``herdr map``). Only managed bindings are torn down
    when their pane closes — so the "herdr lifecycle *is* mycelium lifecycle"
    reconcile never removes a mapping a human placed by hand.
    """

    room: str
    handle: str
    pane: str
    kind: str | None = None
    managed: bool = False
    #: The folder it works in, which is where a restart starts it again.
    cwd: str | None = None
    #: The agent CLI's own session in this pane, as herdr last reported it, so a
    #: restart or a rename resumes its conversation rather than starting a new one.
    session: str | None = None

    @property
    def key(self) -> str:
        return f"{self.room}/{self.handle.lstrip('@')}"


#: What herdr accepts as an agent name (its own rule, from ``invalid_agent_name``).
_HERDR_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
_HERDR_NAME_MAX = 32


def herdr_name(room: str, handle: str) -> str:
    """The name herdr shows for ``handle``'s agent in ``room``: readable, unique per machine.

    herdr names are unique across the machine, while a handle is unique only in
    its room, so the name carries both (``reviewer_mycelium-general``). ``_``
    appears only between the two. When either had to change to fit herdr's
    rule, or the pair is longer than herdr allows (then the room is cut), a
    short hash of the pair keeps it unique. Only a label: who a pane is comes
    from the registry, never from this name.
    """

    def clean(text: str) -> str:
        return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-") or "x"

    raw = handle.lstrip("@")
    h, r = clean(raw), clean(room)
    if not h[0].isalpha():
        h = f"a{h}"
    name = f"{h}_{r}"
    if len(name) <= _HERDR_NAME_MAX and (h, r) == (raw, room):
        return name
    tag = hashlib.sha1(f"{room}/{raw}".encode()).hexdigest()[:4]
    room_room = _HERDR_NAME_MAX - len(h) - len(tag) - 2
    if room_room < 1:
        return f"{h[: _HERDR_NAME_MAX - len(tag) - 1]}_{tag}"
    return f"{h}_{r[:room_room].rstrip('-_')}-{tag}"


def session_of(agent: dict | None) -> str | None:
    """The agent CLI's session id herdr reports for a live agent, or ``None``."""
    found = (agent or {}).get("agent_session")
    if isinstance(found, dict) and found.get("kind") == "id" and found.get("value"):
        return str(found["value"])
    return None


@dataclass(frozen=True)
class WakeResult:
    """Outcome of a wake attempt. ``ok`` gates whether the message was handed off."""

    ok: bool
    pane: str
    status: str | None
    detail: str
    raw: dict | None = None


def build_wake_prompt(room: str, handle: str) -> str:
    """The prompt injected into a herdr-managed agent to run one coordination turn.

    Tells the (already-context-rich) resident agent to drain its pending mycelium
    turn and reply through the room. Kept explicit so the agent needs no state
    beyond its own accumulated context.
    """
    h = handle.lstrip("@")
    return (
        f"[mycelium wake] You have a pending coordination message in mycelium room "
        f"'{room}' addressed to you as '@{h}'. Run one turn now: "
        f"`mycelium await --room {room} --handle {h} --json --timeout 5` to read it, "
        f"reason about the returned prompt using your full context, then post your reply "
        f'with `mycelium respond --room {room} --handle {h} --body "<your reply>"`. '
        f"Your reply flows through the room, not this terminal."
    )


def build_assigned_prompt(room: str, handle: str, key: str, title: str | None = None) -> str:
    """The doorbell for a row just filed for this agent: go take it."""
    h = handle.lstrip("@")
    what = f"'{title}' ({key})" if title else key
    return (
        f"[mycelium] The task {what} in room '{room}' was given to you as '@{h}'. "
        f"Claim it (`mycelium board claim {key} --room {room} --to @{h}`), read its thread "
        f"(`mycelium board messages {key} --room {room}`), do the work, and post what you "
        f'did there with `mycelium board send {key} --room {room} --as {h} --body "..."`.'
    )


def build_mention_prompt(room: str, handle: str) -> str:
    """A doorbell, not a payload: nudge the agent that messages are waiting.

    Deliberately carries no message text — the room transcript is the source of
    truth, so the agent reads it itself (seeing everything, in order, nothing
    lost) and keeps full agency: catch up now, or finish what it's doing and
    address mycelium after. This also sidesteps the accumulate/dedup/first-await
    problems that come with trying to hand the messages over inline.
    """
    h = handle.lstrip("@")
    # Read through ``await``, not the room's message list: it hands over the
    # mention and everything said before it, tells the room this agent is
    # responding, and names the task a turn was asked in.
    return (
        f"[mycelium] You were mentioned in room '{room}'. "
        f"Run `mycelium await --room {room} --handle {h} --json --timeout 5` to read it "
        f"with everything said since your last turn, then reply with "
        f'`mycelium respond --room {room} --handle {h} --body "..."`. '
        f"Reply where you were asked: if the turn names a task, add `--task <task>` "
        f"so it lands in that task's thread; without it, it lands in the room."
    )


def _write_atomic(path: Path, data: dict) -> None:
    """Replace ``path`` with ``data`` as JSON in one step, so a reader never
    sees it half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    """Hold ``path``'s lock file while a change is read, made and saved."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a") as lock:
        try:
            import fcntl
        except ImportError:  # Windows: one runner per machine writes it
            yield
            return
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


class HerdrRegistry:
    """JSON-file registry of ``handle -> pane`` mappings under ``~/.mycelium/herdr``.

    Keyed by ``room/handle`` so the same handle can bind different panes across
    rooms. Best-effort: a corrupt/missing file reads as empty rather than raising,
    keeping the wake path resilient.
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or (get_mycelium_dir() / "herdr" / "registry.json")

    @property
    def path(self) -> Path:
        return self._path

    @property
    def _bindings_path(self) -> Path:
        """Sibling file holding the durable ``workspace -> room`` bindings."""
        return self._path.parent / "bindings.json"

    def _load(self) -> dict[str, dict]:
        try:
            raw = json.loads(self._path.read_text())
        except (FileNotFoundError, ValueError, OSError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, data: dict[str, dict]) -> None:
        _write_atomic(self._path, data)

    @contextlib.contextmanager
    def _updating(self) -> Iterator[dict[str, dict]]:
        """The registry, to change in place and save, one writer at a time.

        The runner's sync pass and any ``mycelium`` command can write at once,
        so each change reads, edits and saves under a lock, and the file is
        replaced whole, never left half written. A file that doesn't parse is
        set aside beside it (``registry.json.unreadable``) rather than saved
        over as empty, which would forget every binding.
        """
        with _locked(self._path):
            try:
                text = self._path.read_text()
            except FileNotFoundError:
                text = ""
            try:
                raw = json.loads(text) if text.strip() else {}
            except ValueError:
                raw = None
            if not isinstance(raw, dict):
                self._path.replace(self._path.with_name(self._path.name + ".unreadable"))
                _log.warning(
                    "herdr registry %s didn't parse; set aside, starting a new one", self._path
                )
                raw = {}
            yield raw
            _write_atomic(self._path, raw)

    @staticmethod
    def _mapping(room: str, handle: str, entry: dict) -> HerdrPaneMapping:
        return HerdrPaneMapping(
            room=room,
            handle=handle,
            pane=entry["pane"],
            kind=entry.get("kind"),
            managed=bool(entry.get("managed", False)),
            cwd=entry.get("cwd") or None,
            session=entry.get("session") or None,
        )

    def all(self) -> list[HerdrPaneMapping]:
        out: list[HerdrPaneMapping] = []
        for key, entry in self._load().items():
            room, _, handle = key.partition("/")
            if not room or not handle or not isinstance(entry, dict) or not entry.get("pane"):
                continue
            out.append(self._mapping(room, handle, entry))
        return sorted(out, key=lambda m: m.key)

    def get(self, room: str, handle: str) -> HerdrPaneMapping | None:
        h = handle.lstrip("@")
        entry = self._load().get(f"{room}/{h}")
        if not isinstance(entry, dict) or not entry.get("pane"):
            return None
        return self._mapping(room, h, entry)

    def set(self, mapping: HerdrPaneMapping) -> None:
        """Write ``mapping``. A folder or session it doesn't say is kept from
        before, for the same pane and the same kind of agent.

        The workspace sync rewrites a pane's mapping without knowing which
        folder the agent was started in or which session it's in, and those
        are what a restart starts it again with. Another pane or kind is
        another agent.
        """
        with self._updating() as data:
            raw = data.get(mapping.key)
            before: dict = raw if isinstance(raw, dict) else {}
            same = before.get("pane") == mapping.pane and mapping.kind in (None, before.get("kind"))
            entry: dict = {"pane": mapping.pane, "kind": mapping.kind, "managed": mapping.managed}
            cwd = mapping.cwd or (before.get("cwd") if same else None)
            if cwd:
                entry["cwd"] = cwd
            session = mapping.session or (before.get("session") if same else None)
            if session:
                entry["session"] = session
            data[mapping.key] = entry

    def move(self, room: str, handle: str, pane: str) -> bool:
        """Rebind ``handle`` in ``room`` to ``pane``, keeping its kind, folder and
        session: its agent was resumed there. Returns whether it was bound."""
        with self._updating() as data:
            entry = data.get(f"{room}/{handle.lstrip('@')}")
            if not isinstance(entry, dict):
                return False
            entry["pane"] = pane
            return True

    def note_sessions(self, worked: dict[str, str], seen: dict[str, str] | None = None) -> None:
        """Record, for each mapped pane, the session its agent last worked in.

        ``worked`` is the session herdr reports for each pane whose agent is
        working; ``seen`` is every session it reports, idle ones too. A pane with no session on record takes the one
        seen; one with a session keeps it until its agent works in another. A
        pane that comes back from a herdr restart as a fresh session, idle and
        empty, so never replaces the conversation a restart should resume.

        A session another binding has on record is that agent's, wherever it
        runs now (an agent resumed by hand into a pane herdr gave out again), so
        it's never copied onto the binding that names this pane: a restart of
        that one would resume the other's conversation.

        Called with what herdr says now, so the session outlives the pane: once
        an agent has stopped, or its pane has closed, herdr no longer reports it.
        """
        if not self._load():
            return
        with self._updating() as data:
            owners = {
                str(e["session"]): key
                for key, e in data.items()
                if isinstance(e, dict) and e.get("session")
            }
            for key, entry in data.items():
                if not isinstance(entry, dict):
                    continue
                pane = str(entry.get("pane"))
                session = worked.get(pane) or (
                    (seen or {}).get(pane) if not entry.get("session") else None
                )
                if not session or entry.get("session") == session:
                    continue
                if owners.get(session, key) != key:
                    continue
                entry["session"] = session

    def remove(self, room: str, handle: str) -> bool:
        key = f"{room}/{handle.lstrip('@')}"
        if key not in self._load():
            return False
        with self._updating() as data:
            return data.pop(key, None) is not None

    # ── workspace -> room bindings ────────────────────────────────────────────
    # The durable unit of the sync bridge: "this herdr workspace's live agents are
    # this room's members." Kept in a sibling file so a bare `herdr sync` can
    # reconcile every bound workspace with no arguments.

    def bindings(self) -> dict[str, str]:
        """All ``workspace -> room`` bindings (empty on a missing/corrupt file)."""
        try:
            raw = json.loads(self._bindings_path.read_text())
        except (FileNotFoundError, ValueError, OSError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(w): str(r) for w, r in raw.items() if w and isinstance(r, str) and r}

    def bind(self, workspace: str, room: str) -> None:
        """Bind a herdr ``workspace`` to a mycelium ``room`` (idempotent upsert)."""
        with _locked(self._bindings_path):
            data = self.bindings()
            data[workspace] = room
            _write_atomic(self._bindings_path, data)

    def unbind(self, workspace: str) -> bool:
        """Forget a workspace binding. Returns whether one was present."""
        with _locked(self._bindings_path):
            data = self.bindings()
            if workspace not in data:
                return False
            del data[workspace]
            _write_atomic(self._bindings_path, data)
            return True


class HerdrBridge:
    """Typed, fail-soft facade over the ``herdr`` CLI.

    The CLI invocation is injectable (``runner``) so tests exercise the parsing
    and wake logic without a live herdr server.
    """

    def __init__(
        self,
        *,
        binary: str = "herdr",
        runner: Callable[[list[str]], subprocess.CompletedProcess] | None = None,
        registry: HerdrRegistry | None = None,
    ) -> None:
        self._binary = binary
        self._runner = runner or self._default_runner
        self.registry = registry or HerdrRegistry()

    def _default_runner(self, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(  # noqa: S603 - args are code-built, never shell-interpolated
            [self._binary, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=call_timeout(args),
        )

    def _invoke(self, args: list[str]) -> subprocess.CompletedProcess:
        """Run one herdr call. One that gives no answer in time raises ``OSError``,
        like a herdr that isn't there, so a hung server stops a caller rather than
        holding it forever."""
        what = "herdr " + " ".join(args[:2])
        started = time.monotonic()
        try:
            proc = self._runner(args)
        except subprocess.TimeoutExpired as e:
            _log.error("%s gave no answer in %dms; gave up", what, ms(started))
            raise OSError(f"{what} gave no answer in {e.timeout:.0f}s") from e
        except OSError as e:
            _log.warning("%s failed: %s", what, e)
            raise
        slow(_log, what, started)
        return proc

    # ── availability ─────────────────────────────────────────────────────────

    def binary_present(self) -> bool:
        """Cheap check: is the ``herdr`` executable on PATH?"""
        return shutil.which(self._binary) is not None

    def available(self) -> bool:
        """Is herdr usable right now (binary present *and* server reachable)?

        Best-effort and swallows all errors — this gates the opt-in wake path, so
        "not sure" must read as "no, fall back to the cursor."
        """
        if not self.binary_present():
            return False
        try:
            self.list_agents()
        except HerdrError:
            return False
        return True

    # ── raw call + JSON ──────────────────────────────────────────────────────

    def _run_json(self, args: list[str]) -> dict:
        if not self.binary_present():
            raise HerdrUnavailableError("herdr binary not found on PATH")
        try:
            proc = self._invoke(args)
        except OSError as e:  # binary vanished between check and exec, etc.
            raise HerdrUnavailableError(str(e)) from e
        if proc.returncode != 0:
            detail = (
                _extract_error(proc.stderr) or (proc.stderr or "").strip() or "herdr call failed"
            )
            # A dead server surfaces as a connection error on stderr; treat that
            # as unavailable so callers fall back rather than surface a scary error.
            if _looks_like_server_down(proc.stderr):
                raise HerdrUnavailableError(detail)
            raise HerdrError(detail)
        try:
            return json.loads(proc.stdout)
        except ValueError as e:
            raise HerdrError(f"could not parse herdr output: {e}") from e

    # ── agent surface ────────────────────────────────────────────────────────

    def list_agents(self) -> list[dict]:
        """Live agents as dicts (``agent``, ``agent_status``, ``pane_id``, …)."""
        result = self._run_json(["agent", "list"]).get("result", {})
        agents = result.get("agents", [])
        return agents if isinstance(agents, list) else []

    def tab_labels(self, workspace: str | None = None) -> dict[str, str]:
        """Map ``tab_id -> label`` (the user-set tab name), optionally scoped.

        The tab label is a far more meaningful handle source than a pane id — it's
        what the user named the work ("pr review", "explore herdr"). Empty on any
        herdr error so callers fall back to pane-derived names.
        """
        args = ["tab", "list"]
        if workspace:
            args += ["--workspace", workspace]
        try:
            tabs = self._run_json(args).get("result", {}).get("tabs", [])
        except HerdrError:
            return {}
        return {
            str(t["tab_id"]): str(t.get("label") or "")
            for t in tabs
            if isinstance(t, dict) and t.get("tab_id")
        }

    def list_panes(self) -> list[dict]:
        """Every open pane (``pane_id``, ``workspace_id``…), with an agent in it or not."""
        result = self._run_json(["pane", "list"]).get("result", {})
        panes = result.get("panes", []) if isinstance(result, dict) else []
        return panes if isinstance(panes, list) else []

    def workspace_labels(self) -> dict[str, str]:
        """Map ``workspace_id -> label``; empty on a herdr error."""
        try:
            result = self._run_json(["workspace", "list"]).get("result", {})
        except HerdrError:
            return {}
        workspaces = result.get("workspaces", []) if isinstance(result, dict) else []
        return {
            str(w["workspace_id"]): str(w.get("label") or "")
            for w in workspaces
            if isinstance(w, dict) and w.get("workspace_id")
        }

    def get_agent(self, target: str) -> dict | None:
        """One agent's live state, or ``None`` if no agent occupies ``target``."""
        try:
            result = self._run_json(["agent", "get", target]).get("result", {})
        except HerdrError:
            return None
        # `agent get` wraps the agent under `result.agent` (or returns it flat).
        agent = result.get("agent", result)
        return agent if isinstance(agent, dict) and agent.get("pane_id") else None

    def read_pane(self, pane: str, *, lines: int = 6) -> str | None:
        """The last non-blank lines on ``pane``'s screen, to show a person; ``None`` if unread.

        Never parsed for meaning: what an agent's prompt says is the agent's own
        and changes with its version.
        """
        if not self.binary_present():
            return None
        args = ["pane", "read", pane, "--source", "visible", "--lines", str(lines)]
        try:
            proc = self._invoke(args)
        except OSError:
            return None
        if proc.returncode != 0:
            return None
        text = proc.stdout or ""
        try:
            parsed = json.loads(text)
        except ValueError:
            pass
        else:
            result = parsed.get("result", parsed) if isinstance(parsed, dict) else None
            found = (
                next((result[k] for k in ("text", "content", "lines") if k in result), None)
                if isinstance(result, dict)
                else None
            )
            text = "\n".join(map(str, found)) if isinstance(found, list) else str(found or "")
        kept = [line.rstrip() for line in text.splitlines() if line.strip()]
        return "\n".join(kept[-lines:]) or None

    def prompt(
        self,
        target: str,
        text: str,
        *,
        wait: bool = True,
        until: str | None = None,
        timeout_ms: int | None = None,
    ) -> dict:
        """Inject ``text`` + Enter into the agent at ``target``.

        Returns the parsed ``result``. Raises :class:`HerdrError` on a stall /
        timeout / server error (the CLI's own error contract).
        """
        args = ["agent", "prompt", target, text]
        if wait:
            args.append("--wait")
        if until:
            args += ["--until", until]
        if timeout_ms is not None:
            args += ["--timeout", str(timeout_ms)]
        return self._run_json(args).get("result", {})

    # ── making panes ─────────────────────────────────────────────────────────

    @staticmethod
    def _env_args(env: dict[str, str] | None) -> list[str]:
        return [arg for k, v in (env or {}).items() for arg in ("--env", f"{k}={v}")]

    def create_workspace(
        self, label: str, *, cwd: str | None = None, env: dict[str, str] | None = None
    ) -> tuple[str, str]:
        """Open a new workspace; ``(workspace id, its first pane id)``.

        Opened without taking focus, so the terminal the caller runs in stays
        where it is.
        """
        args = ["workspace", "create", "--label", label, "--no-focus"]
        if cwd:
            args += ["--cwd", cwd]
        args += self._env_args(env)
        result = self._run_json(args).get("result", {})
        workspace = str((result.get("workspace") or {}).get("workspace_id") or "")
        pane = str((result.get("root_pane") or {}).get("pane_id") or "")
        if not workspace or not pane:
            raise HerdrError("herdr created a workspace but named no workspace or pane")
        return workspace, pane

    def split_pane(
        self,
        pane: str,
        *,
        direction: str = "right",
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> str:
        """Split ``pane``; return the new pane's id."""
        args = ["pane", "split", pane, "--direction", direction, "--no-focus"]
        if cwd:
            args += ["--cwd", cwd]
        args += self._env_args(env)
        result = self._run_json(args).get("result", {})
        new = str((result.get("pane") or {}).get("pane_id") or "")
        if not new:
            raise HerdrError("herdr split a pane but named no new pane")
        return new

    def create_tab(
        self,
        workspace: str,
        *,
        label: str | None = None,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
    ) -> tuple[str, str]:
        """Open a new tab in ``workspace``; ``(tab id, its first pane id)``."""
        args = ["tab", "create", "--workspace", workspace, "--no-focus"]
        if label:
            args += ["--label", label]
        if cwd:
            args += ["--cwd", cwd]
        args += self._env_args(env)
        result = self._run_json(args).get("result", {})
        tab = str((result.get("tab") or {}).get("tab_id") or "")
        pane = str((result.get("root_pane") or {}).get("pane_id") or "")
        if not tab or not pane:
            raise HerdrError("herdr created a tab but named no tab or pane")
        return tab, pane

    def rename_tab(self, tab: str, label: str) -> None:
        """Set the name herdr shows for ``tab``."""
        self._run_json(["tab", "rename", tab, label])

    def pane_layout(self, pane: str) -> list[dict]:
        """The panes of ``pane``'s tab, each with its ``rect`` (cells)."""
        layout = self._run_json(["pane", "layout", "--pane", pane]).get("result", {})
        panes = (layout.get("layout") or {}).get("panes", [])
        return [p for p in panes if isinstance(p, dict) and p.get("pane_id")]

    def place_pane(
        self,
        room: str,
        workspace: str | None,
        *,
        handle: str | None = None,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        per_tab: int = PANES_PER_TAB,
    ) -> tuple[str, str]:
        """A new pane for an agent of ``room``; ``(workspace, pane)``.

        In ``workspace`` when it is still open: the largest pane of the first
        tab with room is split in half along its longer side, so panes stay
        even (two side by side, then a 2x2 grid). A tab holds ``per_tab``
        panes; past that the pane opens a new tab. With no workspace, or one
        that is gone, a new workspace labelled ``room``. The tab is named after
        the agents in it (``@a @b``), unless someone named it otherwise.
        """
        placed = None
        if workspace:
            try:
                placed = workspace, self._place_in(workspace, cwd, env, max(1, per_tab))
            except HerdrUnavailableError:
                raise
            except HerdrError:
                _log.info("herdr workspace %s is gone; opening a new one for %s", workspace, room)
        workspace, pane = placed or self.create_workspace(room, cwd=cwd, env=env)
        if handle:
            self._label_tab(room, workspace, pane, handle)
        return workspace, pane

    def _tabs(self, workspace: str) -> list[dict]:
        tabs = self._run_json(["tab", "list", "--workspace", workspace]).get("result", {})
        tabs = tabs.get("tabs", []) if isinstance(tabs, dict) else []
        return [t for t in tabs if isinstance(t, dict) and t.get("tab_id")]

    def _place_in(
        self,
        workspace: str,
        cwd: str | None,
        env: dict[str, str] | None,
        per_tab: int,
    ) -> str:
        tabs = self._tabs(workspace)
        if not tabs:
            raise HerdrError(f"herdr has no workspace {workspace}")
        tab = next((t for t in tabs if int(t.get("pane_count") or 0) < per_tab), None)
        if tab is None:
            return self.create_tab(workspace, cwd=cwd, env=env)[1]
        in_tab = [
            str(p["pane_id"])
            for p in self.list_panes()
            if p.get("workspace_id") == workspace and p.get("tab_id") == tab["tab_id"]
        ]
        if not in_tab:
            raise HerdrError(f"herdr tab {tab['tab_id']} has no panes")
        target, direction = _split_target(self.pane_layout(in_tab[0]))
        return self.split_pane(target or in_tab[-1], direction=direction, cwd=cwd, env=env)

    def _label_tab(self, room: str, workspace: str, pane: str, handle: str) -> None:
        """Name ``pane``'s tab after the agents in it, ``handle`` added.

        Only a tab herdr numbered or Mycelium named (every word an ``@handle``):
        one a person named keeps their name. A handle of ``room`` whose agent
        now runs outside the tab is dropped. Best-effort, as a name is cosmetic.
        """
        try:
            panes = [p for p in self.list_panes() if p.get("workspace_id") == workspace]
            tab_id = next((p.get("tab_id") for p in panes if str(p["pane_id"]) == pane), None)
            tab = next((t for t in self._tabs(workspace) if t["tab_id"] == tab_id), None)
            if tab is None:
                return
            label = str(tab.get("label") or "")
            words = label.split()
            if label != str(tab.get("number")) and not named_by_mycelium(label):
                return
            here = {str(p["pane_id"]) for p in panes if p.get("tab_id") == tab_id}
            moved = {m.handle for m in self.registry.all() if m.room == room and m.pane not in here}
            kept = [w[1:] for w in words if w.startswith("@") and w[1:] not in moved]
            new = _tab_label(kept, handle)
            if new != label:
                self.rename_tab(str(tab_id), new)
        except HerdrError as e:
            _log.info("couldn't name the herdr tab of @%s: %s", handle, e)

    def rename_in_tab(self, pane: str, old: str, new: str) -> None:
        """Swap ``@old`` for ``@new`` in the name of ``pane``'s tab.

        Only a tab Mycelium named (every word an ``@handle``); one a person
        named keeps their name. Best-effort, as a name is cosmetic.
        """
        try:
            row = next((p for p in self.list_panes() if str(p.get("pane_id")) == pane), None)
            if row is None or row.get("tab_id") is None or row.get("workspace_id") is None:
                return
            tab_id = row["tab_id"]
            tab = next(
                (t for t in self._tabs(str(row["workspace_id"])) if t["tab_id"] == tab_id), None
            )
            words = str((tab or {}).get("label") or "").split()
            if not words or not all(w.startswith("@") for w in words) or f"@{old}" not in words:
                return
            self.rename_tab(
                str(tab_id), " ".join(f"@{new}" if w == f"@{old}" else w for w in words)
            )
        except HerdrError as e:
            _log.info("couldn't rename @%s in its herdr tab: %s", old, e)

    def close_pane(self, pane: str) -> None:
        """Close ``pane``, ending whatever runs in it."""
        self._run_json(["pane", "close", pane])

    def process_info(self, pane: str) -> dict:
        """What runs in ``pane``: ``shell_pid``, ``foreground_process_group_id``
        and ``foreground_processes`` (each ``pid``, ``name``, ``argv``). ``{}``
        when herdr doesn't say."""
        result = self._run_json(["pane", "process-info", "--pane", pane]).get("result", {})
        info = result.get("process_info") if isinstance(result, dict) else None
        return info if isinstance(info, dict) else {}

    def send_keys(self, pane: str, *keys: str) -> None:
        """Press ``keys`` in ``pane`` (herdr's names: ``esc``, ``enter``...)."""
        self._run_quiet(["pane", "send-keys", pane, *keys])

    def past_first_run(
        self, pane: str, kind: str | None, passed: list[str] | None = None
    ) -> str | None:
        """Get the agent in ``pane`` past a first-run screen its CLI shows, where
        a key does it with nothing to choose; else say what it's waiting on.

        ``None`` when the pane shows none of the screens ``kind`` is known to
        show (or can't be read), so a prompt can go in. Otherwise what the person
        has to answer there, like a sign-in, and nothing is typed into it.
        What each key pressed did for the person, when its screen says, is
        added to ``passed``.
        """
        from mycelium.integrations.agents import AgentKind, of_kind

        if not kind:
            return None
        known = of_kind(kind)
        # A CLI with no first-run screens of its own never has its screen read.
        if type(known).first_run is AgentKind.first_run:
            return None
        # The folder it runs in, as herdr sees its process, for a screen that names one.
        running = self.get_agent(pane) or {}
        folder = str(running.get("foreground_cwd") or running.get("cwd") or "") or None
        pressed = 0
        while True:
            screen = self.read_pane(pane, lines=FIRST_RUN_LINES)
            seen = known.first_run(screen, folder) if screen else None
            if seen is None:
                return None
            # Still there after its key, or one only the person can answer.
            if seen.key is None or pressed >= FIRST_RUN_KEYS:
                return seen.what
            try:
                self.send_keys(pane, seen.key)
            except HerdrError:
                return seen.what
            if passed is not None and seen.done and seen.done not in passed:
                passed.append(seen.done)
            pressed += 1
            time.sleep(FIRST_RUN_SETTLE_S)

    def _run_quiet(self, args: list[str]) -> None:
        """Run a herdr command that prints nothing when it works."""
        if not self.binary_present():
            raise HerdrUnavailableError("herdr binary not found on PATH")
        try:
            proc = self._invoke(args)
        except OSError as e:
            raise HerdrUnavailableError(str(e)) from e
        if proc.returncode != 0:
            raise HerdrError(
                _extract_error(proc.stderr) or (proc.stderr or "").strip() or "herdr call failed"
            )

    def run_in_pane(self, pane: str, command: str) -> None:
        """Type ``command`` into ``pane``'s shell and run it."""
        self._run_quiet(["pane", "run", pane, command])

    def rename_agent(self, target: str, name: str) -> None:
        """Set the name herdr shows for the agent at ``target``."""
        self._run_quiet(["agent", "rename", target, name])

    def integrations(self) -> dict[str, bool] | None:
        """Each herdr integration, and whether it's current; ``None`` if herdr can't say.

        A current integration tells herdr which session its agent is in, so
        herdr restarts the agent in that session after its server restarts.
        One not installed, outdated or needing repair doesn't.
        """
        if not self.binary_present():
            return None
        try:
            proc = self._invoke(["integration", "status"])
        except OSError:
            return None
        if proc.returncode != 0:
            return None
        out: dict[str, bool] = {}
        for line in (proc.stdout or "").splitlines():
            name, sep, state = line.partition(":")
            if sep and name.strip():
                out[name.strip()] = state.strip().startswith("current")
        return out or None

    def available_integrations(self) -> set[str] | None:
        """The integrations whose agent CLI herdr finds installed here, named as
        :meth:`integrations` names them; ``None`` if herdr can't say.

        herdr's own answer (``integration.list``'s ``available``), so whether an
        agent CLI is installed is never worked out here."""
        listed = self.api("integration.list")
        found = listed.get("integrations") if isinstance(listed, dict) else None
        if not isinstance(found, list):
            return None
        return {
            str(i["target"]).replace("_", "-")
            for i in found
            if isinstance(i, dict) and i.get("available") and i.get("target")
        }

    def api(self, method: str, params: dict | None = None) -> dict[str, Any] | None:
        """One call on herdr's socket API, its ``result``; ``None`` when herdr
        isn't answering or refused it. For what herdr's CLI has no command for."""
        import socket

        path = os.environ.get("HERDR_SOCKET_PATH") or str(
            Path.home() / ".config" / "herdr" / "herdr.sock"
        )
        request = {"id": "mycelium", "method": method, "params": params or {}}
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(5)
                s.connect(path)
                s.sendall(json.dumps(request).encode() + b"\n")
                answer = b""
                while not answer.endswith(b"\n"):
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    answer += chunk
            result = json.loads(answer).get("result")
        except (OSError, ValueError, AttributeError):
            return None
        return result if isinstance(result, dict) else None

    def install_integration(self, name: str) -> None:
        """Install (or bring up to date) herdr's integration ``name``.

        It writes a hook into that agent CLI's own settings, so it only ever
        runs on a yes from the person.
        """
        self._run_quiet(["integration", "install", name])

    def supported_kinds(self) -> set[str] | None:
        """The agent kinds ``herdr agent start --kind`` accepts, read from its own help.

        ``None`` when herdr is missing or its help no longer lists them, so a
        caller can tell "herdr starts none of these" from "couldn't tell".
        """
        if not self.binary_present():
            return None
        try:
            proc = self._invoke(["agent", "start", "--help"])
        except OSError:
            return None
        found = _POSSIBLE_KINDS.search(proc.stdout or "")
        if not found:
            return None
        return {k.strip() for k in found.group(1).split(",") if k.strip()}

    def version(self) -> str | None:
        """herdr's version string, or ``None`` when it can't be read."""
        if not self.binary_present():
            return None
        try:
            proc = self._invoke(["--version"])
        except OSError:
            return None
        out = (proc.stdout or "").strip()
        return out.removeprefix("herdr").strip() or None if proc.returncode == 0 else None

    def server_version(self) -> str | None:
        """The running server's version (the client's is :meth:`version`), or ``None``."""
        if not self.binary_present():
            return None
        try:
            proc = self._invoke(["status", "server"])
        except OSError:
            return None
        if proc.returncode != 0:
            return None
        for line in (proc.stdout or "").splitlines():
            label, _, value = line.partition(":")
            if label.strip() == "version" and value.strip():
                return value.strip()
        return None

    def start_agent(
        self,
        name: str,
        kind: str,
        pane: str,
        *,
        agent_args: list[str] | None = None,
        timeout_ms: int = 60000,
    ) -> dict:
        """Start an interactive ``kind`` agent named ``name`` in ``pane``; wait until it is ready.

        ``agent_args`` are passed through to the agent's own command line.
        """
        args = ["agent", "start", name, "--kind", kind, "--pane", pane]
        args += ["--timeout", str(timeout_ms)]
        if agent_args:
            args += ["--", *agent_args]
        return self._run_json(args).get("result", {})

    # ── the wake orchestration ───────────────────────────────────────────────

    def wake(
        self,
        mapping: HerdrPaneMapping,
        prompt_text: str,
        *,
        timeout_ms: int,
        wait: bool = True,
    ) -> WakeResult:
        """Wake the agent bound to ``mapping`` for one coordination turn.

        Only wakes an ``idle``/``done`` agent: a ``working``/``blocked`` agent is
        left alone so its message holds on the durable cursor (waking mid-turn
        would race the current turn — see the design doc's "wake-while-working").
        A stale mapping (no agent at the pane) also fails soft.

        ``wait=False`` hands the prompt over and returns at once, rather than
        waiting for the turn it starts to settle, so one caller can wake several
        agents that then work at the same time.
        """
        agent = self.get_agent(mapping.pane)
        if agent is None:
            return WakeResult(
                ok=False,
                pane=mapping.pane,
                status=None,
                detail=f"no live agent at pane {mapping.pane} (stale mapping?)",
            )
        status = str(agent.get("agent_status") or "unknown")
        if status not in _WAKEABLE_STATES:
            return WakeResult(
                ok=False,
                pane=mapping.pane,
                status=status,
                detail=f"agent is '{status}' — holding on the cursor rather than waking mid-turn",
            )
        try:
            result = self.prompt(
                mapping.pane, prompt_text, wait=wait, timeout_ms=timeout_ms if wait else None
            )
        except HerdrError as e:
            return WakeResult(
                ok=False, pane=mapping.pane, status=status, detail=f"wake failed: {e}"
            )
        settled = _settled_status(result)
        return WakeResult(
            ok=True,
            pane=mapping.pane,
            status=settled or status,
            detail=f"woke agent at {mapping.pane}" + (f" (settled: {settled})" if settled else ""),
            raw=result,
        )


def _tab_label(handles: list[str], handle: str) -> str:
    """``@a @b``: the handles in a tab, ``handle`` last, each once."""
    return " ".join(f"@{h}" for h in [*(h for h in handles if h != handle), handle])


def named_by_mycelium(label: str) -> bool:
    """Whether a tab's name is one Mycelium gave it (every word an ``@handle``).

    Such a tab holds agents Mycelium started, and its name lists them, so it is
    never a name for a new member.
    """
    words = label.split()
    return bool(words) and all(w.startswith("@") for w in words)


def _split_target(panes: list[dict]) -> tuple[str | None, str]:
    """The largest pane in a tab layout, and the side to split it along."""
    sized = [
        (int(r.get("width") or 0), int(r.get("height") or 0), str(p["pane_id"]))
        for p in panes
        if isinstance(r := p.get("rect"), dict)
    ]
    if not sized:
        return None, "right"
    width, height, pane = max(sized, key=lambda s: s[0] * s[1])
    return pane, "right" if width >= _SPLIT_RIGHT_ASPECT * height else "down"


def call_timeout(args: list[str]) -> float:
    """How long the herdr call ``args`` may take: :data:`CALL_TIMEOUT_S`, plus
    the call's own ``--timeout`` when it waits on an agent."""
    if "--timeout" in args:
        try:
            return int(args[args.index("--timeout") + 1]) / 1000 + CALL_TIMEOUT_S
        except (IndexError, ValueError):
            pass
    return CALL_TIMEOUT_S


def _extract_error(stderr: str | None) -> str | None:
    """Pull a human message out of herdr's JSON-on-stderr error, if present."""
    if not stderr:
        return None
    for line in reversed(stderr.strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            err = obj.get("error") or obj.get("message")
            if isinstance(err, dict):
                return err.get("message") or err.get("code") or json.dumps(err)
            if isinstance(err, str):
                return err
    return None


def _looks_like_server_down(stderr: str | None) -> bool:
    if not stderr:
        return False
    low = stderr.lower()
    return any(s in low for s in ("connection refused", "no such file", "socket", "not running"))


def _settled_status(result: dict) -> str | None:
    """Best-effort read of the settled agent_status from a prompt result."""
    for key in ("agent_status", "status", "state"):
        val = result.get(key)
        if isinstance(val, str):
            return val
    agent = result.get("agent")
    if isinstance(agent, dict):
        val = agent.get("agent_status")
        if isinstance(val, str):
            return val
    return None
