# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Lean message envelope helpers for the CLI (stdlib only).

A small, dependency-free counterpart to
``fastapi-backend/app/services/message_format.py`` rather than a copy of its
pydantic model tree. It does two things:

1. **Read** a recorded message: pull the sender, recipients, message id, kind,
   and the human-facing text.
2. **Build a reply**: an ``exchange`` envelope parented on the message it
   answers, wrapped in a content dict under the additive ``envelope`` key.

The reply is emitted in the **exact shape** the backend's
``message_format.envelope_to_dict(message_format.build_envelope(kind=exchange, ...))`` produces, so the
backend persister's ``message_format.parse_envelope`` (pydantic-validating) accepts it
unchanged. Keep this shape in sync with the backend if the message version
moves; the source of truth for the shape is ``app.services.message_format`` /
``app.services.message_models``.
"""

from __future__ import annotations

import uuid
from typing import Any

# Mirror the backend envelope constants (``app.services.message_format``).
PROTOCOL = "mycelium-message"
SUBPROTOCOL = "mycelium"
VERSION = "1"

# How episode and topic URNs start, and the prefixes a hub from before 3.1
# used, read as the current ones.
EPISODE_URN_PREFIX = "urn:mycelium:episode:"
TOPIC_URN_PREFIX = "urn:mycelium:topic:"
LEGACY_URN_PREFIXES = {
    "urn:ioc:mycelium:episode:": EPISODE_URN_PREFIX,
    "urn:concept:mycelium:": TOPIC_URN_PREFIX,
}

# The additive key a message rides under inside a message's content JSON.
CONTENT_ENVELOPE_KEY = "envelope"
# The key older records carry their envelope under; read, never written.
LEGACY_CONTENT_ENVELOPE_KEY = "l9"
# How a frame carrying a whole recorded envelope names its ``message_type``
# (``envelope_exchange``, ``envelope_knowledge``, ...), and how an older hub
# named it.
FRAME_TYPE_PREFIX = "envelope_"
LEGACY_FRAME_TYPE_PREFIX = "l9_"

# The content field carrying the human-facing message body (matches the HTTP
# ``MessageCreate.content`` semantics). A connector reads it to prompt the turn
# and writes it on the reply.
CONTENT_TEXT_KEY = "content"

# ``exchange`` is the kind for room turns (ticks/replies/human messages). The
# connector only wakes on and only emits this kind; system envelopes
# (``commit``/``knowledge``) are observed but never trigger a spawn.
EXCHANGE_KIND = "exchange"

# ``knowledge`` is the memory-sync kind: a ``knowledge`` message
# carries markdown content the connector writes into its local store + reindexes
# (push-with-content). It never wakes a turn; it updates the working set.
KNOWLEDGE_KIND = "knowledge"

# The payload type of a **ping**: the one line a write into a thread raises into
# the room. It carries the thread's URN, who wrote and the message id — never the
# prose, which is the whole reason a room with six agents arguing inside a task
# stays readable. Mirrors the backend's ``app.services.message_format.PING_PAYLOAD_TYPE``;
# ``contracts/message-wire.json`` is the drift guard both suites assert against.
PING_PAYLOAD_TYPE = "ping"

# The payload type of a **notice**: the board moved (a task filed, claimed,
# resolved, a pull request changed). Its ``subkind`` is one of
# :data:`NOTICE_SUBKINDS`, and an ``upstream`` one says what changed in
# ``change``, one of :data:`UPSTREAM_CHANGES`. Mirrors the backend's
# ``NOTICE_PAYLOAD_TYPE``; frozen in ``contracts/message-wire.json``.
NOTICE_PAYLOAD_TYPE = "notice"
NOTICE_SUBKINDS = frozenset(
    {
        "filed",
        "claimed",
        "released",
        "resolved",
        "blocked",
        "unblocked",
        "expired",
        "quiet",
        "floor",
        "upstream",
        "check",
    }
)
UPSTREAM_CHANGES = frozenset(
    {
        "opened",
        "review_requested",
        "approved",
        "changes_requested",
        "ci_failed",
        "ci_passed",
        "merged",
        "closed",
    }
)


#: The frame types a room's chat raises into its channel rather than leaving to
#: the inspector: someone joined, a negotiation agreed, a memory landed. Frozen
#: as ``raise_up_types`` in ``contracts/channel-surface.json``, which the app's
#: channel (``components/event-stream.tsx``) asserts too. The TUI's chat reads
#: it; ``room watch`` draws more than this (ticks, and with ``--all`` raw memory
#: changes and every frame the chat leaves out) on purpose.
RAISE_UP_TYPES = frozenset(
    {
        "coordination_join",
        "coordination_consensus",
        "envelope_knowledge",
    }
)


class MessageValidationError(ValueError):
    """A hand-crafted envelope's kind/subkind falls outside the wire vocabulary."""


# Kind -> allowed subkinds. Mirrors the backend's authoritative table
# (``app.services.message_format.VALID_SUBKINDS``) byte-for-byte; see
# ``contracts/message-wire.json`` for the drift guard both suites assert
# against. An empty/None subkind is always valid, whatever the kind.
VALID_SUBKINDS: dict[str, frozenset[str]] = {
    "knowledge": frozenset({"query", "distillation", "extraction", "feedback"}),
    "commit": frozenset({"converged", "resolved", "rejected"}),
    "intent": frozenset({"coordinator-assignment", "mission"}),
    # ``counter``/``accept``/``reject`` are the negotiation-move subkinds a
    # coordination reply carries (see the backend's ``EXCHANGE_MOVE_SUBKINDS``);
    # ``team-formation`` predates them. ``amend`` revises an earlier message (its
    # parents carry that message's id), and ``reaction`` puts an emoji on one.
    # An empty/None subkind stays valid.
    "exchange": frozenset({"team-formation", "counter", "accept", "reject", "amend", "reaction"}),
    "contingency": frozenset({"negotiation"}),
}

VALID_KINDS: frozenset[str] = frozenset(VALID_SUBKINDS)


def validate_kind(kind: str) -> None:
    """Reject a kind outside the message kinds."""
    if kind not in VALID_KINDS:
        raise MessageValidationError(f"invalid kind {kind!r} (allowed: {sorted(VALID_KINDS)})")


def validate_subkind(kind: str, subkind: str | None) -> None:
    """Reject a subkind outside the allowed table for ``kind`` (mirrors the backend)."""
    if not subkind:
        return
    allowed = VALID_SUBKINDS.get(kind, frozenset())
    if subkind not in allowed:
        raise MessageValidationError(
            f"invalid subkind {subkind!r} for kind={kind} (allowed: {sorted(allowed)})"
        )


def room_episode(room: str) -> str:
    """The room's live-episode URN; must match the backend's ``message_format.episode_urn``."""
    return f"{EPISODE_URN_PREFIX}{room}:live"


def canonical_urn(urn: str) -> str:
    """``urn`` with a legacy prefix replaced by the current one (a hub from
    before 3.1 still sends them); any other string as it is."""
    for old, new in LEGACY_URN_PREFIXES.items():
        if urn.startswith(old):
            return new + urn[len(old) :]
    return urn


def is_room_episode(room: str, episode: str | None) -> bool:
    """Whether ``episode`` is the room itself rather than a thread in it."""
    return episode is None or canonical_urn(episode) == room_episode(room)


def room_topic(room: str) -> str:
    """The room's topic URN; must match the backend's ``message_format.topic_urn``."""
    return f"{TOPIC_URN_PREFIX}{room}"


def build_envelope_content(
    *,
    kind: str,
    subkind: str | None = None,
    sender: str,
    recipients: list[str] | None = None,
    episode: str,
    parents: list[str] | None = None,
    topic: str | None = None,
    text: str = "",
    message_id: str | None = None,
    payload_type: str = "data",
    payload_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a full content dict for a hand-crafted envelope of any kind/subkind.

    The general form: :func:`build_reply_content` is the ``exchange``-reply
    specialization; this builds any other kind (a ``commit``, a ``knowledge``
    write, an odd subkind). Raises :class:`MessageValidationError` if ``subkind``
    isn't valid for ``kind``.
    """
    validate_subkind(kind, subkind)

    actors: list[dict[str, str]] = [{"id": sender, "role": "agent"}]
    actors += [{"id": r, "role": "agent"} for r in (recipients or [])]

    header: dict[str, Any] = {
        "protocol": PROTOCOL,
        "subprotocol": SUBPROTOCOL,
        "version": VERSION,
        "kind": kind,
    }
    if subkind:
        header["subkind"] = subkind
    # ``participants.groups`` is required-but-nullable in the schema; the
    # backend restores an explicit null after ``exclude_none``, so we mirror
    # that here for a clean re-validation.
    header["participants"] = {"actors": actors, "groups": None}
    header["message"] = {
        "id": message_id or str(uuid.uuid4()),
        "parents": list(parents or []),
        "episode": episode,
    }
    if topic:
        header["context"] = {"topic": topic}

    envelope: dict[str, Any] = {
        "header": header,
        "payload": {"type": payload_type, "data": payload_data or {}},
    }
    return {CONTENT_TEXT_KEY: text, CONTENT_ENVELOPE_KEY: envelope}


def build_reply_content(
    *,
    sender: str,
    recipients: list[str],
    episode: str,
    parents: list[str],
    topic: str | None = None,
    text: str = "",
    message_id: str | None = None,
    payload_type: str = "reply",
    payload_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a full content dict for an agent reply: ``{content, envelope: <envelope>}``.

    The envelope is an ``exchange`` (no subkind, always valid), with ``sender``
    as the first actor and ``recipients`` after it, parented on ``parents`` (the
    message that woke the agent) so the backend's causal ordering + transcript
    stay correct.
    """
    return build_envelope_content(
        kind=EXCHANGE_KIND,
        sender=sender,
        recipients=recipients,
        episode=episode,
        parents=parents,
        topic=topic,
        text=text,
        message_id=message_id,
        payload_type=payload_type,
        payload_data=payload_data,
    )


def envelope_of(content: dict[str, Any]) -> dict[str, Any]:
    """The envelope embedded in a content dict, or ``{}`` if it has none.

    Reads :data:`CONTENT_ENVELOPE_KEY`, then :data:`LEGACY_CONTENT_ENVELOPE_KEY`
    for a record written before the key was renamed.
    """
    env = content.get(CONTENT_ENVELOPE_KEY) or content.get(LEGACY_CONTENT_ENVELOPE_KEY)
    return env if isinstance(env, dict) else {}


def frame_kind(message_type: str) -> str | None:
    """The envelope kind a frame's ``message_type`` names (``envelope_exchange``
    is ``exchange``), or ``None`` for a frame that is not a recorded envelope.

    Accepts the ``l9_<kind>`` spelling an older hub sends.
    """
    for prefix in (FRAME_TYPE_PREFIX, LEGACY_FRAME_TYPE_PREFIX):
        if message_type.startswith(prefix):
            return message_type.removeprefix(prefix)
    return None


def _actors(content: dict[str, Any]) -> list[dict[str, Any]]:
    env = envelope_of(content) or {}
    participants = env.get("header", {}).get("participants", {})
    actors = participants.get("actors")
    return [a for a in actors if isinstance(a, dict)] if isinstance(actors, list) else []


def sender_of(content: dict[str, Any]) -> str | None:
    """The sending handle (first actor), by convention."""
    actors = _actors(content)
    if not actors:
        return None
    sender = actors[0].get("id")
    return sender if isinstance(sender, str) else None


def recipients_of(content: dict[str, Any]) -> list[str]:
    """The recipient handles (every actor after the sender)."""
    return [a["id"] for a in _actors(content)[1:] if isinstance(a.get("id"), str)]


def message_id_of(content: dict[str, Any]) -> str | None:
    """The message id (used to parent a reply)."""
    env = envelope_of(content) or {}
    mid = env.get("header", {}).get("message", {}).get("id")
    return mid if isinstance(mid, str) else None


def episode_of(content: dict[str, Any]) -> str | None:
    env = envelope_of(content) or {}
    ep = env.get("header", {}).get("message", {}).get("episode")
    return ep if isinstance(ep, str) else None


def topic_of(content: dict[str, Any]) -> str | None:
    env = envelope_of(content) or {}
    topic = env.get("header", {}).get("context", {}).get("topic")
    return topic if isinstance(topic, str) else None


def kind_of(content: dict[str, Any]) -> str | None:
    env = envelope_of(content) or {}
    kind = env.get("header", {}).get("kind")
    return kind if isinstance(kind, str) else None


def payload_data_of(content: dict[str, Any]) -> dict[str, Any]:
    """The message payload ``data`` dict of a message (empty when absent).

    Used to read a ``knowledge`` message's carried memory write (key + markdown
    content + version) so the connector can apply it locally.
    """
    env = envelope_of(content) or {}
    data = env.get("payload", {}).get("data")
    return data if isinstance(data, dict) else {}


def payload_type_of(content: dict[str, Any]) -> str | None:
    """The message payload ``type`` of a message (e.g. ``message``/``reply``/``keepalive``)."""
    env = envelope_of(content) or {}
    ptype = env.get("payload", {}).get("type")
    return ptype if isinstance(ptype, str) else None


def ping_of(content: dict[str, Any]) -> dict[str, Any] | None:
    """The thread a ping is about, or ``None`` when this isn't one.

    ``{"episode": <urn>, "sender": <handle>, "message": <id>}`` — enough to open
    the thread and no use to anyone trying to read it without.
    """
    if payload_type_of(content) != PING_PAYLOAD_TYPE:
        return None
    return payload_data_of(content)


def notice_of(content: dict[str, Any]) -> dict[str, Any] | None:
    """The board move a notice says, or ``None`` when this isn't one.

    Its ``data``: ``subkind`` and the row's ``key`` always, then whichever of
    ``title``, ``episode``, ``by``, ``kind``, ``for``, ``change`` and ``ref``
    the move has.
    """
    if payload_type_of(content) != NOTICE_PAYLOAD_TYPE:
        return None
    data = payload_data_of(content)
    key, subkind = data.get("key"), data.get("subkind")
    if not (isinstance(key, str) and key and isinstance(subkind, str) and subkind):
        return None
    return data


def _iter_text(value: Any) -> list[str]:
    """Every string leaf in a nested value (mirrors the persister's scan)."""
    out: list[str] = []
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            out.extend(_iter_text(v))
    elif isinstance(value, list):
        for v in value:
            out.extend(_iter_text(v))
    return out


def human_text_of(content: dict[str, Any]) -> str:
    """The human-facing body a spawned turn should read.

    Prefers the canonical ``content`` field; otherwise joins every string leaf
    outside the envelope (so a message that carried its text elsewhere
    still reaches the agent).
    """
    text = content.get(CONTENT_TEXT_KEY)
    if isinstance(text, str) and text.strip():
        return text
    parts: list[str] = []
    for key, value in content.items():
        if key in (CONTENT_ENVELOPE_KEY, LEGACY_CONTENT_ENVELOPE_KEY):
            continue
        parts.extend(t for t in _iter_text(value) if t.strip())
    return "\n".join(parts)
