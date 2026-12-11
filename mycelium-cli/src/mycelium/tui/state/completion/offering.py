# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the composer's list offers for what's being typed, from what it
knows, and what it would need read from the hub to say more:

- a mention: the room's members, then ``@here`` and ``@all`` with how many
  each reaches once that's counted (:mod:`.mentions`);
- ``[[``: the room's memories; ``/``: at the start of a message the commands
  (the one place they run), then the room's skills (:mod:`.references`);
- a command's argument: its values (:mod:`..commands.offers`), opening with
  none lit when the argument is optional and nothing's typed of it yet, so
  enter still sends what's there.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from mycelium import mentions
from mycelium.tui.state.commands import offers, signatures
from mycelium.tui.state.completion import mentions as mention_offers
from mycelium.tui.state.completion import references
from mycelium.tui.state.completion.typing import Offer

if TYPE_CHECKING:
    from mycelium.tui.state.commands.machines import Runner
    from mycelium.tui.state.completion.typing import Typing
    from mycelium.tui.state.memory import Listing, Skill
    from mycelium.tui.state.model import Episode, Handle, Member

#: What the list would need read to say more.
type Ask = Literal["reach", "memories", "skills", "machines"]


@dataclass(frozen=True)
class Known:
    """What the composer knows that the list offers from."""

    members: Mapping[Handle, Member] = field(default_factory=dict)
    you: Handle | None = None
    #: The thread being written in, None for the room's channel.
    episode: Episode | None = None
    #: How many the groups reach there, once counted.
    reach: mention_offers.Reach | None = None
    memories: Sequence[Listing] = ()
    skills: Sequence[Skill] = ()
    #: The person's own connected machines.
    machines: Sequence[Runner] = ()


@dataclass(frozen=True)
class Offering:
    found: list[Offer]
    ask: Ask | None = None
    #: Whether the list opens with its first row lit.
    lit: bool = True


def offering(text: str, cursor: int, typing: Typing, known: Known) -> Offering:
    """What the list offers for ``typing``, at ``cursor`` in ``text``."""
    match typing.kind:
        case "mention":
            found = mention_offers.offered(
                typing,
                known.members,
                known.you,
                in_task=known.episode is not None,
                reach=known.reach,
            )
            groups = any(o.id in mentions.GROUPS for o in found)
            return Offering(found, "reach" if groups else None)
        case "memory":
            return Offering(references.memories(typing, known.memories), "memories")
        case "skill":
            commands = _commands(typing) if typing.start == 0 else []
            return Offering(commands + references.skills(typing, known.skills), "skills")
        case "arg":
            return _arguments(text, cursor, typing, known)


def _commands(typing: Typing) -> list[Offer]:
    return [
        Offer(f"command:{c.name}", f"/{c.name}", f"/{c.name}", c.about)
        for c in signatures.COMMANDS
        if c.name.startswith(typing.query)
    ]


def _arguments(text: str, cursor: int, typing: Typing, known: Known) -> Offering:
    parsed = signatures.parse(text, cursor)
    arg = parsed.arg if parsed is not None else None
    if parsed is None or arg is None or arg.choices is None:
        return Offering([])
    values = offers.Known(
        keys=tuple(m.key for m in known.memories),
        members=known.members,
        runners=tuple(known.machines),
    )
    ask: Ask | None = None
    if arg.choices in {"harness", "folder", "machine"}:
        ask = "machines"
    elif arg.choices == "memory-key":
        ask = "memories"
    found = offers.offered(parsed, typing.query, values)
    return Offering(found, ask, lit=not (arg.optional and not typing.query))
