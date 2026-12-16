# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Who a herdr pane really belongs to: the registry checked against herdr.

A pane id (``w4:p3``) is not identity. herdr gives the ids out again after its
server restarts, and an agent resumed by hand lands in whichever pane it was
resumed in, so the registry's ``room/handle -> pane`` can point at a pane that
now runs another agent, or at none. What does survive a resume is the agent
CLI's own session id, which herdr reports for each live agent and the registry
records for each binding (``note_sessions``).

So a binding's recorded session wins over its pane:

- the binding whose recorded session is running in a pane is that pane's agent,
  wherever its pane points (it has moved there);
- a binding whose recorded session is running in *another* pane is stale for the
  pane it names, and never authority there;
- with no session to go by, the pane's binding is trusted as before, and when
  two share it, the name herdr shows (set from the handle) picks between them.

Pure functions over the registry's mappings and herdr's ``agent list``, so the
caller's identity, wake delivery, presence and ``mycelium machine`` all decide
the same way.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from mycelium.integrations.herdr.bridge import HerdrPaneMapping, herdr_name, session_of


@dataclass(frozen=True)
class Owner:
    """Whose a pane is.

    ``mapping`` is the binding it belongs to, or ``None`` when no binding is
    left or more than one is (``candidates``). ``moved`` says the binding names
    another pane but its session runs here. ``stale`` are bindings that name
    this pane though their own session runs elsewhere.
    """

    pane: str
    mapping: HerdrPaneMapping | None
    candidates: list[HerdrPaneMapping] = field(default_factory=list)
    stale: list[HerdrPaneMapping] = field(default_factory=list)
    moved: bool = False


def live_by_pane(agents: Iterable[dict]) -> dict[str, dict]:
    """herdr's live agents by pane id."""
    return {str(a["pane_id"]): a for a in agents if a.get("pane_id")}


def session_panes(agents: Iterable[dict]) -> dict[str, str]:
    """Each live session, and the pane it runs in."""
    return {s: str(a["pane_id"]) for a in agents if a.get("pane_id") and (s := session_of(a))}


def _named(mapping: HerdrPaneMapping, name: str | None) -> bool:
    return bool(name) and name in (
        mapping.handle.lstrip("@"),
        herdr_name(mapping.room, mapping.handle),
    )


def owner_of(pane: str, mappings: list[HerdrPaneMapping], agents: list[dict]) -> Owner:
    """Whose ``pane`` is, by the registry checked against what herdr says runs there."""
    live = live_by_pane(agents).get(pane) or {}
    session = session_of(live)
    if session:
        by_session = [m for m in mappings if m.session == session]
        here = [m for m in by_session if m.pane == pane]
        if len(by_session) == 1 or len(here) == 1:
            found = by_session[0] if len(by_session) == 1 else here[0]
            return Owner(pane=pane, mapping=found, candidates=[found], moved=found.pane != pane)
    running = session_panes(agents)
    named_here = [m for m in mappings if m.pane == pane]
    stale = [
        m
        for m in named_here
        if m.session and m.session != session and running.get(m.session, pane) != pane
    ]
    rest = [m for m in named_here if m not in stale]
    if len(rest) > 1 and (by_name := [m for m in rest if _named(m, live.get("name"))]):
        rest = by_name
    return Owner(
        pane=pane,
        mapping=rest[0] if len({m.key for m in rest}) == 1 else None,
        candidates=rest,
        stale=stale,
    )


def pane_for(
    mapping: HerdrPaneMapping, mappings: list[HerdrPaneMapping], agents: list[dict]
) -> str | None:
    """The pane ``mapping``'s agent runs in now, for a wake or its presence.

    Where its recorded session runs, when herdr reports it; else the pane it
    names, unless that pane now runs a session another binding recorded, which
    makes it that agent's (``None``).
    """
    running = session_panes(agents)
    if mapping.session and mapping.session in running:
        return running[mapping.session]
    there = session_of(live_by_pane(agents).get(mapping.pane))
    if (
        there
        and there != mapping.session
        and any(m.session == there for m in mappings if m.key != mapping.key)
    ):
        return None
    return mapping.pane


def claim_refusal(
    target: HerdrPaneMapping | None,
    pane: str,
    mappings: list[HerdrPaneMapping],
    agents: list[dict],
) -> str | None:
    """Why ``pane`` can't be bound to ``target``, or ``None`` when it can.

    A command in an agent's pane acts as that agent only, so rebinding the pane
    must not be a way to become another: whoever answers a prompt in the pane
    is usually the agent itself. A pane may take only a binding that is stale,
    one whose agent provably isn't running anywhere else, and never a handle
    nothing has bound yet.
    """
    if target is None:
        return (
            "nothing on this computer is bound to that agent, so there's nothing to claim. "
            "From your own terminal, `mycelium herdr map <handle> <pane>` binds one."
        )
    # Whoever this pane belongs to now, by its session or, with none on
    # record, by its binding: while that might be another agent, the command
    # may be that agent, so it can't take a different one.
    owner = owner_of(pane, mappings, agents)
    if others := [m for m in owner.candidates if m.key != target.key]:
        mine = others[0]
        running_here = session_of(live_by_pane(agents).get(pane))
        how = "runs" if mine.session and mine.session == running_here else "is bound to"
        return (
            f"this pane {how} @{mine.handle} ({mine.room}), so it can't be bound to "
            f"@{target.handle}. From your own terminal, `mycelium herdr unmap {mine.handle} "
            f'--room "{mine.room}"` frees it if that binding is wrong.'
        )
    elsewhere = session_panes(agents).get(target.session) if target.session else None
    if elsewhere and elsewhere != pane:
        return f"@{target.handle} is running in herdr pane {elsewhere}."
    named = live_by_pane(agents).get(target.pane)
    if not target.session and target.pane != pane and named is not None:
        return (
            f"an agent is running in herdr pane {target.pane}, the pane @{target.handle} is "
            f"bound to, and nothing says it isn't @{target.handle}."
        )
    return None


@dataclass(frozen=True)
class Conflict:
    """A binding that can't be trusted as it stands, and what's wrong with it.

    ``kind`` is ``shared`` (more than one binding names one pane and nothing
    tells them apart), ``moved`` (its session runs in another pane than the one
    it names) or ``taken`` (the pane it names runs another binding's session).
    """

    kind: str
    mapping: HerdrPaneMapping
    pane: str
    other: HerdrPaneMapping | None = None


def conflicts(mappings: list[HerdrPaneMapping], agents: list[dict]) -> list[Conflict]:
    """Every binding that names the wrong pane, or shares one, by what herdr says now."""
    running = session_panes(agents)
    by_session = {m.session: m for m in mappings if m.session}
    found: list[Conflict] = []
    for m in mappings:
        now = running.get(m.session) if m.session else None
        if now and now != m.pane:
            found.append(Conflict("moved", m, now))
            continue
        there = session_of(live_by_pane(agents).get(m.pane))
        owner = by_session.get(there) if there else None
        if owner is not None and owner.key != m.key:
            found.append(Conflict("taken", m, m.pane, owner))
    reported = {c.mapping.key for c in found}
    panes: dict[str, list[HerdrPaneMapping]] = {}
    for m in mappings:
        if m.key not in reported:
            panes.setdefault(m.pane, []).append(m)
    for pane, sharing in panes.items():
        if len(sharing) > 1 and owner_of(pane, sharing, agents).mapping is None:
            found.extend(
                Conflict("shared", m, pane, next(o for o in sharing if o is not m)) for m in sharing
            )
    return found
