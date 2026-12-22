# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Who is calling: the hub, the handle, the room and the credential, in one place.

Every command needs four answers before it can talk to a room: which hub,
acting as whom, in which room, and with what credential. Each answer can come
from several places, and they are tried in the same order for all four:

1. **flag**: what the command was given (``--as``, ``--room``).
2. **environment**: what whoever started this process set, which is how an
   agent whose host passes it an environment is told who it is
   (``MYCELIUM_API_URL``, ``MYCELIUM_AGENT_HANDLE``, ``MYCELIUM_ROOM_ID``, the
   agent token variables).
3. **herdr pane**: the agent herdr's registry maps this process's pane to
   (``HERDR_PANE_ID``). herdr gives a pane the same id after its server
   restarts but brings the agent back without the environment it was started
   with, so this is how a restored agent is still told who it is.
4. **membership**: what ``mycelium join`` saved in this folder, found by walking
   up from the current folder the way git finds ``.git``. This is how an agent
   whose host passes it no environment knows who it is.
5. **machine**: this machine's own setup: ``config.toml``, ``mycelium login``,
   ``mycelium iam``, and the hub's ``whoami`` for that login.
6. **desktop app**, for the hub only: the hub the desktop app joins in client
   mode (``~/.mycelium/desktop.json``), when ``config.toml`` names none of its
   own. It's read, never copied into ``config.toml``, so it follows the app:
   switch the app back to running its own hub, or remove it, and the CLI goes
   back to this machine's setting.
7. **default**.

``identity.resolve_actor``, ``commands.room._resolve_room``,
``client.auth_headers`` and ``MyceliumConfig.load`` keep their signatures and
ask this module, so a way of running agents that needs a new source adds it
here, once. ``mycelium whoami --sources`` prints what each answer was and where
it came from (:func:`explain`).
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

if TYPE_CHECKING:
    from mycelium.config import MyceliumConfig

#: Where ``mycelium join`` saves a membership, under a folder's ``.mycelium/``.
MEMBERSHIP_FILE = "member.json"

HANDLE_ENV = "MYCELIUM_AGENT_HANDLE"
ROOM_ENVS = ("MYCELIUM_ROOM_ID", "MYCELIUM_CHANNEL_ID")
HUB_ENV = "MYCELIUM_API_URL"
#: What herdr sets in each of its panes, and keeps across its server's restarts.
PANE_ENV = "HERDR_PANE_ID"
#: What the runner sets in each pane it starts an agent in.
AGENT_PANE_ENV = "MYCELIUM_AGENT_PANE"

FLAG, ENVIRONMENT, PANE, MEMBERSHIP, MACHINE, DESKTOP, DEFAULT = (
    "flag",
    "environment",
    "pane",
    "membership",
    "machine",
    "desktop app",
    "default",
)

#: The hub ``config.server.api_url`` names when nothing sets it.
DEFAULT_HUB = "http://localhost:8000"
#: What the desktop app writes down about the programs it started, under ``~/.mycelium/``.
STARTED_FILE = "desktop-started.json"
#: The names this computer goes by in a hub's address.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


# ── membership: what `mycelium join` saved ───────────────────────────────────


@dataclass(frozen=True)
class Membership:
    """This folder's membership of a room, as ``mycelium join`` saved it."""

    hub: str
    room: str
    handle: str
    token: str | None
    token_expires_at: str | None
    joined_at: str
    #: The ``member.json`` it was read from.
    path: Path

    @property
    def folder(self) -> Path:
        """The folder that joined (the one holding ``.mycelium/``)."""
        return self.path.parent.parent

    def token_expired(self) -> bool:
        if not self.token_expires_at:
            return False
        try:
            return datetime.fromisoformat(self.token_expires_at) <= datetime.now(UTC)
        except ValueError:
            return False


def membership_path(folder: Path) -> Path:
    return folder / ".mycelium" / MEMBERSHIP_FILE


def find_membership(start: Path | None = None) -> Membership | None:
    """The membership of ``start`` (the current folder) or the nearest folder above it."""
    try:
        current = (start or Path.cwd()).resolve()
    except OSError:
        return None
    for folder in (current, *current.parents):
        path = membership_path(folder)
        if path.is_file():
            return _read(path)
    return None


def _read(path: Path) -> Membership | None:
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not all(raw.get(k) for k in ("hub", "room", "handle")):
        return None
    return Membership(
        hub=str(raw["hub"]),
        room=str(raw["room"]),
        handle=str(raw["handle"]),
        token=raw.get("token") or None,
        token_expires_at=raw.get("token_expires_at") or None,
        joined_at=str(raw.get("joined_at") or ""),
        path=path,
    )


def save_membership(
    folder: Path,
    *,
    hub: str,
    room: str,
    handle: str,
    token: str | None,
    token_expires_at: str | None,
) -> Membership:
    """Save a membership in ``folder``: readable only by its owner, and ignored by git."""
    path = membership_path(folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    ignore = path.parent / ".gitignore"
    if not ignore.exists():
        # A membership holds a token. Keep it out of the repository the agent
        # works in, whatever else that repository's .gitignore says, and keep
        # this file out too, so joining leaves nothing for `git status` to show.
        ignore.write_text(f"{MEMBERSHIP_FILE}\n.gitignore\n")
    body = {
        "hub": hub.rstrip("/"),
        "room": room,
        "handle": handle,
        "token": token,
        "token_expires_at": token_expires_at,
        "joined_at": datetime.now(UTC).isoformat(),
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(json.dumps(body, indent=2) + "\n")
    path.chmod(0o600)
    membership = _read(path)
    assert membership is not None  # noqa: S101 - we just wrote it
    return membership


def remove_membership(folder: Path) -> bool:
    path = membership_path(folder)
    if not path.exists():
        return False
    path.unlink()
    return True


# ── the herdr pane: who the registry says runs in this one ───────────────────


@dataclass(frozen=True)
class PaneAgent:
    """The agent herdr's registry maps this process's pane to.

    ``handle`` or ``room`` is ``None`` when the registry maps the pane to more
    than one, so neither is guessed. ``session`` is the agent CLI's session
    herdr says runs in the pane, when it says.
    """

    pane: str
    handle: str | None
    room: str | None
    session: str | None = None


@functools.cache
def _live_agents() -> tuple[dict, ...]:
    """What herdr says runs in each pane, asked once per command; empty when
    herdr can't be asked."""
    from mycelium.integrations.herdr import HerdrBridge, HerdrError

    try:
        return tuple(HerdrBridge().list_agents())
    except (HerdrError, OSError):
        return ()


def pane_agent() -> PaneAgent | None:
    """Who runs in this herdr pane, or ``None`` outside one the registry maps.

    A pane id alone isn't identity: herdr gives ids out again, and an agent
    resumed by hand lands in whichever pane it was resumed in. So the registry
    is checked against the session herdr says runs here (``panes.owner_of``):
    the binding whose session it is wins, wherever its pane points, and is
    moved here; a binding naming this pane whose session runs elsewhere is
    stale and says nothing. With herdr unreachable, the registry answers alone.
    """
    pane = os.environ.get(PANE_ENV, "").strip()
    if not pane:
        return None
    from mycelium.integrations.herdr.bridge import HerdrRegistry, session_of
    from mycelium.integrations.herdr.panes import live_by_pane, owner_of

    registry = HerdrRegistry()
    try:
        mappings = registry.all()
    except OSError:
        return None
    if not mappings:
        return None
    agents = list(_live_agents())
    owner = owner_of(pane, mappings, agents)
    session = session_of(live_by_pane(agents).get(pane))
    if owner.mapping is not None and owner.moved:
        # Its agent was resumed in this pane: its binding follows it.
        with contextlib.suppress(OSError):
            registry.move(owner.mapping.room, owner.mapping.handle, pane)
        _warn_once(
            f"note: @{owner.mapping.handle} in {owner.mapping.room} now runs in herdr pane {pane} "
            f"(its session was resumed here), so its binding moved from {owner.mapping.pane}."
        )
    if not owner.candidates:
        return None
    handles = {m.handle.lstrip("@") for m in owner.candidates}
    rooms = {m.room for m in owner.candidates}
    return PaneAgent(
        pane=pane,
        handle=handles.pop() if len(handles) == 1 else None,
        room=rooms.pop() if len(rooms) == 1 else None,
        session=session,
    )


# ── the four answers ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Answer:
    value: str | None
    source: str


def config_overlay(files_hub: str | None = None) -> dict[str, Any]:
    """What a membership, or else the desktop app, says about the hub and the
    room, as config. ``files_hub`` is the hub ``config.toml`` names, if any.

    ``MyceliumConfig.load`` merges this between the config files and the
    environment, so every reader of ``config.server.api_url`` and
    ``config.rooms.active`` sees the answer, an environment variable still wins
    over it, and ``save`` writes back what the files said rather than this.
    """
    member = find_membership()
    if member is not None:
        return {"server": {"api_url": member.hub}, "rooms": {"active": member.room}}
    joined = _desktop_hub_over(files_hub)
    return {"server": {"api_url": joined}} if joined else {}


def desktop_settings_path() -> Path:
    """Where the desktop app keeps its setting (``desktop.checks`` reads it too)."""
    return Path.home() / ".mycelium" / "desktop.json"


def desktop_hub() -> str | None:
    """The hub the desktop app joins, when it's in client mode."""
    try:
        data = json.loads(desktop_settings_path().read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("mode") != "client":
        return None
    return str(data.get("hubUrl") or "").strip().rstrip("/") or None


def _desktop_hub_over(files_hub: str | None) -> str | None:
    """The app's client-mode hub, unless ``config.toml`` names a hub of its own.

    A ``config.toml`` naming a hub on this computer names none: a whole-config
    save (``mycelium login``, ``iam``) writes every field, defaults included,
    the app points it at the hub it runs here while it runs one, and in client
    mode nothing answers on this computer anyway.
    """
    joined = desktop_hub()
    if joined is None:
        return None
    own = (files_hub or "").strip().rstrip("/")
    here = urlparse(own).hostname in LOCAL_HOSTS
    return joined if own in ("", DEFAULT_HUB) or here else None


def started_path() -> Path:
    """Where the desktop app writes down what it started, each with its pid and port."""
    return Path.home() / ".mycelium" / STARTED_FILE


def app_hub_port(path: Path | None = None) -> int | None:
    """The port the running desktop app started its hub on; ``None`` when it runs none."""
    try:
        started = json.loads((path or started_path()).read_text())
    except (OSError, ValueError):
        return None
    entry = started.get("hub") if isinstance(started, dict) else None
    port = entry.get("port") if isinstance(entry, dict) else None
    return port if isinstance(port, int) and port > 0 else None


def _answers(port: int) -> bool:
    """Whether anything accepts a connection on ``port`` on this computer."""
    import socket

    with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), timeout=0.3):
        return True
    return False


def follow_app_hub(url: str) -> str:
    """``url``, or the desktop app's hub when ``url`` is where that hub was.

    An agent is given the hub's address in its environment when it starts and
    keeps it. If the app restarts and its hub comes back on another port, that
    address leads nowhere, so a hub on this computer where nothing answers is
    taken to be the app's old one, and the port the app now names is used. A
    hub elsewhere, or one that answers, is left as it is."""
    parsed = urlparse(url)
    if parsed.hostname not in LOCAL_HOSTS or parsed.port is None:
        return url
    now = app_hub_port()
    if now is None or now == parsed.port or _answers(parsed.port):
        return url
    return parsed._replace(netloc=f"{parsed.hostname}:{now}").geturl()


def hub(config: MyceliumConfig) -> Answer:
    """Which hub. ``config.server.api_url`` already holds the answer; this says why."""
    if os.environ.get(HUB_ENV):
        return Answer(follow_app_hub(os.environ[HUB_ENV]), ENVIRONMENT)
    member = find_membership()
    if member is not None:
        return Answer(member.hub, MEMBERSHIP)
    replaced = config._membership_overrides.get(("server", "api_url"))
    if replaced is not None and replaced[1] == config.server.api_url:
        return Answer(config.server.api_url, DESKTOP)
    return Answer(config.server.api_url, MACHINE)


def room(config: MyceliumConfig, flag: str | None = None) -> Answer:
    """Which room, or ``Answer(None, ...)`` when nothing says."""
    if flag:
        return Answer(flag, FLAG)
    for name in ROOM_ENVS:
        if os.environ.get(name):
            return Answer(os.environ[name], ENVIRONMENT)
    agent = pane_agent()
    if agent is not None and agent.room:
        return Answer(agent.room, PANE)
    member = find_membership()
    if member is not None:
        return Answer(member.room, MEMBERSHIP)
    if config.rooms.active:
        return Answer(config.rooms.active, MACHINE)
    return Answer(None, DEFAULT)


def handle(
    config: MyceliumConfig,
    flag: str | None = None,
    *,
    ask_hub: bool = True,
    fallback: str | None = None,
) -> Answer:
    """Acting as whom.

    The machine source asks the hub who this machine's login is (``ask_hub``)
    before the handle set with ``mycelium iam``, because a gated hub attributes a
    write to the token, not to what the CLI claims.

    A process in a herdr pane the registry maps to an agent is that agent, so
    when the pane can't say which one, it is told it is about to act as this
    machine instead.
    """
    from mycelium.identity import LEGACY_ACTOR_SENTINEL

    if flag and flag != LEGACY_ACTOR_SENTINEL:
        return Answer(flag, FLAG)
    env_handle = os.environ.get(HANDLE_ENV, "").strip()
    if env_handle:
        return Answer(env_handle, ENVIRONMENT)
    agent = pane_agent()
    if agent is not None and agent.handle:
        return Answer(agent.handle, PANE)
    # A pane herdr maps to more than one agent is still an agent's pane, never
    # whoever this folder's membership names.
    member = find_membership() if agent is None else None
    if member is not None:
        return Answer(member.handle, MEMBERSHIP)
    found = person(config, ask_hub=ask_hub)
    answer = Answer(found, MACHINE) if found else Answer(fallback, DEFAULT)
    if agent is not None and answer.source == MACHINE:
        _warn_once(
            f"warning: herdr pane {agent.pane} belongs to more than one agent "
            f"({_pane_handles(agent.pane)}), so this acts as @{answer.value}, this "
            f"machine's identity. Pass --as <handle> to act as the agent.",
        )
    return answer


def person(config: MyceliumConfig, *, ask_hub: bool = True) -> str | None:
    """The person whose machine this is: the hub's view of its login, else the
    handle set with ``mycelium iam``.

    The machine source of :func:`handle` on its own, without the flag,
    environment, herdr pane or folder membership an agent acts through. It is
    who owns an agent this machine registers, whichever agent is asking.
    """
    from mycelium.identity import _hub_whoami, get_current_handle

    if ask_hub:
        who = _hub_whoami(config)
        if who and who.handle:
            return str(who.handle)
    return get_current_handle(config) or config.identity.name or None


def _pane_handles(pane: str) -> str:
    from mycelium.integrations.herdr.bridge import HerdrRegistry

    return ", ".join(sorted({f"@{m.handle}" for m in HerdrRegistry().all() if m.pane == pane}))


_WARNED: set[str] = set()


def _warn_once(text: str) -> None:
    if text not in _WARNED:
        _WARNED.add(text)
        print(text, file=sys.stderr)


def credential(config: MyceliumConfig, acting_as: str | None = None) -> Answer:
    """The bearer token a call carries, or ``Answer(None, ...)`` for none.

    An agent's own credential comes first (``agent_credentials``: a token or a
    client from the environment, or one stored for that handle), then the
    membership's token when the call is made as that member, then this
    machine's ``mycelium login`` session, which an agent's pane never gets.
    In an agent's pane, acting as anyone but that agent or one of its
    subagents (``<agent>:<name>``, which the hub checks it started) is refused.
    """
    from mycelium import agent_credentials
    from mycelium.client import current_token

    pane = in_agent_pane()
    if pane and acting_as and not _own_handle(acting_as, pane):
        raise ActingAsOtherError(_refusal(pane, acting_as.lstrip("@")))
    agent_token = agent_credentials.access_token(config, acting_as)
    if agent_token:
        return Answer(agent_token, ENVIRONMENT if _env_credential() else MACHINE)
    if pane and (kept := pane_token()):
        return Answer(kept, PANE)
    member = find_membership()
    # In an agent's pane the membership is lent only to the agent it names:
    # another agent working in that folder sends no token, not that one's.
    who = acting_as or pane
    if (
        member is not None
        and member.token
        and not member.token_expired()
        and (who is None or _own_handle(who, member.handle))
    ):
        return Answer(member.token, MEMBERSHIP)
    session = current_token(config)
    if session is not None:
        return Answer(session.access_token, MACHINE)
    return Answer(None, DEFAULT)


def pane_token() -> str | None:
    """The token the runner keeps for this pane's agent, when it has one that
    hasn't expired.

    Found by the agent rather than by an environment variable, so an agent
    started before the runner gave panes a token file, or one herdr restored
    without its environment, still gets the token the runner keeps for it
    (``agent_credentials.member_token_path``). The room and handle are herdr's
    registry's for this pane, else the pane's environment.
    """
    from mycelium.agent_credentials import member_token_path
    from mycelium.tokens import decode_claims

    agent = pane_agent()
    who = (agent.handle if agent else None) or os.environ.get(HANDLE_ENV, "").strip()
    where = (agent.room if agent else None) or next(
        (os.environ[name] for name in ROOM_ENVS if os.environ.get(name)), None
    )
    if not who or not where:
        return None
    try:
        token = member_token_path(where, who.lstrip("@")).read_text().strip()
    except OSError:
        return None
    expires = decode_claims(token).get("exp") if token else None
    if not token or (isinstance(expires, int | float) and expires <= _now_s()):
        return None
    return token


def _now_s() -> float:
    return datetime.now(UTC).timestamp()


class ActingAsOtherError(Exception):
    """A command in an agent's pane asked to act as someone else."""


def _refusal(pane_handle: str, asked: str) -> str:
    """Why a command in @``pane_handle``'s pane can't act as @``asked``, and the
    way out: which binding said so, and the command that rebinds this pane
    when it's wrong (an agent resumed into a pane herdr gave out again)."""
    agent = pane_agent()
    where = f" in {agent.room}" if agent and agent.room else ""
    pane = agent.pane if agent else os.environ.get(PANE_ENV, "").strip()
    lines = [
        f"this is @{pane_handle}'s pane, so commands here act as @{pane_handle} only, "
        f"not as @{asked}. A subagent of @{pane_handle}'s gets a handle of its own with "
        "`mycelium subagent start <name>`.",
    ]
    if pane:
        lines.append(
            f"That comes from herdr pane {pane}'s binding (@{pane_handle}{where}). If this "
            f"session is really @{asked}, rebind the pane to it with "
            f'`mycelium herdr claim {asked} --room "<its room>"`; '
            "`mycelium machine` lists every binding on this computer."
        )
    return "\n".join(lines)


def in_agent_pane() -> str | None:
    """The agent whose pane this is, when it's one the runner started or herdr's
    registry maps to an agent; ``None`` in a person's own terminal.

    In an agent's pane the person's sign-in is never used and commands act as
    the agent alone (``credential``, ``session_store``). The marks are in the
    environment, which an agent can strip; what holds then is that reading the
    person's sign-in asks the person (``session_store``).
    """
    marked = os.environ.get(AGENT_PANE_ENV, "").strip()
    if marked:
        return (os.environ.get(HANDLE_ENV, "").strip() or marked).lstrip("@")
    agent = pane_agent()
    if agent is not None:
        return (agent.handle or os.environ.get(HANDLE_ENV, "").strip() or "agent").lstrip("@")
    return None


def _env_credential() -> bool:
    from mycelium import agent_credentials

    return any(
        os.environ.get(name)
        for name in (
            agent_credentials.STATIC_TOKEN_ENV,
            agent_credentials.STATIC_TOKEN_FILE_ENV,
            agent_credentials.CLIENT_ID_ENV,
        )
    )


def _same_handle(a: str, b: str) -> bool:
    def norm(h: str) -> str:
        return h.partition("#")[0].strip().lstrip("@").lower()

    return norm(a) == norm(b)


def _own_handle(acting: str, handle: str) -> bool:
    """Whether ``acting`` is ``handle`` or one of its subagents, ``handle:name``.
    A subagent runs in its parent's process, so it posts from the parent's pane
    with the parent's credential; the hub checks it was started."""
    parent, sep, name = acting.partition(":")
    return _same_handle(acting, handle) or bool(sep and name and _same_handle(parent, handle))


def explain(config: MyceliumConfig) -> list[tuple[str, str | None, str]]:
    """Each answer with where it came from: ``[(question, value, source), ...]``.

    The credential is reported by where it came from and whether there is one,
    never by its value.
    """
    cred = Answer(None, DEFAULT)
    with contextlib.suppress(Exception):
        cred = credential(config)
    return [
        ("hub", hub(config).value, hub(config).source),
        ("handle", *_pair(handle(config))),
        ("room", *_pair(room(config))),
        ("credential", "a token" if cred.value else None, cred.source),
    ]


def _pair(answer: Answer) -> tuple[str | None, str]:
    return answer.value, answer.source
