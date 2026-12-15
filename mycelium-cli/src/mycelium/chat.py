# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Posting into a channel and reading it back, wherever the verb was typed.

``mycelium room send`` and ``mycelium board send`` are the same write, and
``room messages`` and ``board messages`` are the same read.  What differs is one
argument: a **thread** — the episode URN of a task — narrows both to that
task's conversation instead of the room's.  A thread is a tag over the room's own
channel, not a second transport, so one implementation handles both scoped and
room-wide reads/writes.

So the surface is chosen by the caller and the transport lives here.  The board's
verbs are the room's verbs, scoped to a row.
"""

from __future__ import annotations

import json as json_module
import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import typer

from mycelium import terminal
from mycelium.client import answered
from mycelium.client import typed_client as _typed_client
from mycelium.message_format import envelope_of, frame_kind
from mycelium.names import who

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from mycelium.config import MyceliumConfig
    from mycelium_backend_client import Client
    from mycelium_backend_client.models import (
        AskCreate,
        AskPosted,
        AwaitTurn,
        MemoryRead,
        MessageAmended,
        MessageInterrupted,
        MessageListResponse,
        MessageRead,
        ReplyRead,
    )
    from mycelium_backend_client.types import Unset


def post(
    config: MyceliumConfig,
    room_name: str,
    *,
    sender_handle: str,
    content: str,
    episode: str | None = None,
    destination: str | None = None,
    json_output: bool = False,
) -> None:
    """Post a broadcast into a room, or into one thread inside it.

    ``destination`` is what the confirmation line calls where it landed; it says
    the row a board send was scoped to, which the room name alone would not.
    """
    from mycelium_backend_client.api.messages import (
        send_message_api_rooms_room_name_messages_post as send_api,
    )
    from mycelium_backend_client.models import MessageCreate, MessageCreateMessageType, MessageRead
    from mycelium_backend_client.types import UNSET

    # As the sender, so an agent's pane posts only as its agent or one of its
    # subagents, as `respond` does (``caller.credential``).
    with _typed_client(config, handle=sender_handle) as client:
        body = MessageCreate(
            sender_handle=sender_handle,
            message_type=MessageCreateMessageType.BROADCAST,
            content=content,
            episode=episode or UNSET,
        )
        result = answered(
            send_api.sync_detailed(room_name=room_name, client=client, body=body), MessageRead
        )

    if json_output:
        terminal.echo(json_module.dumps(result.to_dict(), indent=2, default=str))
        return

    preview = content[:80] + ("…" if len(content) > 80 else "")
    terminal.echo(f"  ↑  {sender_handle} → {destination or room_name}: {preview}")


def reply(
    client: Client, room: str, handle: str, text: str, episode: str | None = None
) -> ReplyRead:
    """Post ``text`` as ``handle``'s reply: into the thread ``episode``, or the room.

    ``mycelium respond`` and :meth:`mycelium.Room.respond` send this.
    """
    from mycelium_backend_client.api.participate import (
        post_reply_api_rooms_room_name_reply_post as reply_api,
    )
    from mycelium_backend_client.models import ReplyBody, ReplyRead
    from mycelium_backend_client.types import UNSET

    body = ReplyBody(handle=handle, text=text, episode=episode or UNSET)
    return answered(reply_api.sync_detailed(room, client=client, body=body), ReplyRead)


def await_turn(
    client: Client,
    room: str,
    handle: str,
    wait: int,
    *,
    episode: str | None = None,
    confirmed: int | None = None,
) -> AwaitTurn | None:
    """One long-poll of up to ``wait`` seconds for ``handle``'s next turn, or ``None``.

    The hub keeps what it hands over unread until :func:`confirm_turn` says it
    arrived; ``confirmed`` is a position owed from a confirmation that didn't
    land, which this request confirms instead. A refusal raises; an answer
    that isn't the hub's JSON raises what the generated client raises reading it.
    """
    from mycelium_backend_client.api.participate import (
        await_message_api_rooms_room_name_await_get as await_api,
    )
    from mycelium_backend_client.errors import UnexpectedStatus
    from mycelium_backend_client.models import AwaitTurn
    from mycelium_backend_client.types import UNSET

    resp = await_api.sync_detailed(
        room,
        client=client,
        handle=handle,
        timeout=wait,
        confirm=True,
        episode=episode or UNSET,
        confirmed=confirmed if confirmed is not None else UNSET,
    )
    if resp.status_code >= 400:  # noqa: PLR2004
        raise UnexpectedStatus(resp.status_code, resp.content)
    return resp.parsed if isinstance(resp.parsed, AwaitTurn) else None


def confirm_turn(
    client: Client, room: str, handle: str, position: int, episode: str | None | Unset
) -> None:
    """Tell the hub a turn arrived, so it marks it read."""
    from mycelium.client import sent_unparsed
    from mycelium_backend_client.api.participate import (
        confirm_delivery_api_rooms_room_name_await_confirm_post as confirm_api,
    )
    from mycelium_backend_client.errors import UnexpectedStatus
    from mycelium_backend_client.models import ConfirmBody

    body = ConfirmBody(handle=handle, position=position, episode=episode)
    # Confirmed once the hub takes it; what it answers with isn't read, so a
    # hub a version apart doesn't make a landed confirm look lost.
    resp = sent_unparsed(confirm_api, client, room, body=body)
    if resp.status_code >= 400:  # noqa: PLR2004
        raise UnexpectedStatus(resp.status_code, resp.content)


def send(
    client: Client,
    room: str,
    sender: str,
    content: str,
    *,
    kind: str = "broadcast",
    to: str | None = None,
    episode: str | None = None,
) -> MessageRead:
    """Post one message into the room, or into the thread ``episode``.

    ``kind`` is the message type (``broadcast``, ``delegate``, ...), and ``to``
    the one member it is for, when it is for one.
    """
    from mycelium_backend_client.api.messages import (
        send_message_api_rooms_room_name_messages_post as send_api,
    )
    from mycelium_backend_client.models import MessageCreate, MessageCreateMessageType, MessageRead
    from mycelium_backend_client.types import UNSET

    body = MessageCreate(
        sender_handle=sender,
        message_type=MessageCreateMessageType(kind),
        content=content,
        recipient_handle=to if to is not None else UNSET,
        episode=episode or UNSET,
    )
    return answered(send_api.sync_detailed(room_name=room, client=client, body=body), MessageRead)


def history(
    client: Client,
    room: str,
    limit: int = 50,
    *,
    episode: str | None = None,
    before: datetime | None = None,
) -> MessageListResponse:
    """The room's newest messages, every thread's included; with ``episode``,
    one thread's. ``before`` reads back from that time."""
    from mycelium_backend_client.api.messages import (
        list_messages_api_rooms_room_name_messages_get as messages_api,
    )
    from mycelium_backend_client.models import MessageListResponse
    from mycelium_backend_client.types import UNSET

    resp = messages_api.sync_detailed(
        room,
        client=client,
        limit=limit,
        episode=episode if episode is not None else UNSET,
        before=before if before is not None else UNSET,
    )
    return answered(resp, MessageListResponse)


def message(client: Client, room: str, message_id: str) -> MessageRead | None:
    """One message by its id, the full one or its first eight characters as
    ``room messages --id`` takes it; None when the room has no such message."""
    from mycelium_backend_client.api.messages import (
        list_messages_api_rooms_room_name_messages_get as messages_api,
    )
    from mycelium_backend_client.models import MessageListResponse

    resp = messages_api.sync_detailed(room, client=client, limit=1, id=message_id)
    found = answered(resp, MessageListResponse).messages
    return found[0] if found else None


def wire(
    client: Client, room: str, limit: int = 200, *, before: datetime | None = None
) -> list[dict[str, Any]]:
    """The room's wire, replayed from its transcript, oldest first: what was
    said and every frame the room raised about it (pings, board notices,
    coordination). Each frame as the hub sent it."""
    from mycelium_backend_client.api.messages import (
        list_wire_api_rooms_room_name_messages_wire_get as wire_api,
    )
    from mycelium_backend_client.types import UNSET

    resp = wire_api.sync_detailed(
        room, client=client, limit=limit, before=before if before is not None else UNSET
    )
    return [item.to_dict() for item in answered(resp, list)]


def stream(
    http: Any,  # noqa: ANN401 - a raw httpx client
    room: str,
    opened: Callable[[Any], None] | None = None,
) -> Iterator[dict[str, Any] | None]:
    """The room's messages as they arrive, through a raw ``httpx`` client.

    Each item is one message, or ``None`` for a line that carried none (a
    keep-alive), so a caller can check a deadline between messages.
    ``opened`` is handed the response once it's open, so a caller can end a
    read that's waiting on a quiet room (``tui.data.feed.hang_up``).
    """
    from urllib.parse import quote

    with http.stream("GET", f"/api/rooms/{quote(room, safe='')}/messages/stream") as response:
        if opened is not None:
            opened(response)
        for raw in response.iter_lines():
            line = raw.strip()
            if not line.startswith("data:"):
                yield None
                continue
            try:
                yield json_module.loads(line[5:].strip())
            except json_module.JSONDecodeError:
                yield None


def amend(
    client: Client, room: str, message_id: str, content: str, sender: str
) -> MessageAmended | None:
    """Correct one of ``sender``'s messages in place.

    ``None`` when there is no such message, it isn't ``sender``'s, or the hub
    won't take the new text.
    """
    from mycelium_backend_client.api.messages import (
        amend_message_api_rooms_room_name_messages_message_id_amend_post as amend_api,
    )
    from mycelium_backend_client.models import MessageAmend, MessageAmended

    body = MessageAmend(content=content, sender_handle=sender)
    resp = amend_api.sync_detailed(room_name=room, message_id=message_id, client=client, body=body)
    if resp.status_code in (403, 404, 422):
        return resp.parsed if isinstance(resp.parsed, MessageAmended) else None
    return answered(resp, MessageAmended)


def interrupt(
    client: Client, room: str, message_id: str, member: str, by: str
) -> MessageInterrupted:
    """Interrupt ``member`` with an existing message: it stops, reads it, and carries on."""
    from mycelium_backend_client.api.messages import (
        interrupt_with_message_api_rooms_room_name_messages_message_id_interrupt_post as interrupt_api,
    )
    from mycelium_backend_client.models import MessageInterrupt, MessageInterrupted

    resp = interrupt_api.sync_detailed(
        room_name=room,
        message_id=message_id,
        client=client,
        body=MessageInterrupt(handle=member, by=by),
    )
    return answered(resp, MessageInterrupted)


def ask(client: Client, room: str, body: AskCreate) -> AskPosted:
    """Put a question to one member, answered with a choice or a value."""
    from mycelium_backend_client.api.asks import create_ask_api_rooms_room_name_asks_post
    from mycelium_backend_client.models import AskPosted

    return answered(
        create_ask_api_rooms_room_name_asks_post.sync_detailed(room, client=client, body=body),
        AskPosted,
    )


def thread_from(client: Client, room: str, message_id: str, by: str) -> MemoryRead:
    """Start a thread from a message in the room's channel; the hub names it
    after the message's first line, and answers with its task."""
    from mycelium_backend_client.api.threads import (
        start_thread_api_rooms_room_name_threads_post as start,
    )
    from mycelium_backend_client.models import MemoryRead, ThreadCreate

    return answered(
        start.sync_detailed(room, client=client, body=ThreadCreate(from_=message_id, handle=by)),
        MemoryRead,
    )


_RELATIVE = re.compile(r"^(\d+)\s*([smhd])$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


def parse_stamp(text: str, *, now: datetime | None = None) -> datetime:
    """A point in time as a reader types one: an ISO 8601 stamp, or an age.

    ``2026-09-03T16:40:00Z`` is the shape every message line's cursor comes back
    in, so a stamp copied off one page pastes straight into the next. ``2h``,
    ``30m``, ``1d`` mean that long ago, for the common "what happened before
    lunch" read where nobody has a stamp yet. Naive stamps are taken as UTC,
    which is how the hub records them.
    """
    raw = text.strip()
    match = _RELATIVE.match(raw)
    if match:
        amount, unit = int(match.group(1)), match.group(2)
        return (now or datetime.now(UTC)) - timedelta(**{_UNITS[unit]: amount})
    try:
        stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise typer.BadParameter(
            f"{text!r} is neither an ISO 8601 stamp nor an age like 2h, 30m or 1d"
        ) from exc
    return stamp.replace(tzinfo=UTC) if stamp.tzinfo is None else stamp


def _checks(config: MyceliumConfig, room_name: str, *, since: datetime) -> dict[str, list[str]]:
    """The verifier's lines still shown in ``room_name``, by the message they go
    under. Empty when the room has none, or the hub has no verifier."""
    from mycelium_backend_client.api.verifier import (
        list_flags_api_rooms_room_name_verifier_flags_get as flags_api,
    )

    try:
        with _typed_client(config) as client:
            flags = answered(
                flags_api.sync_detailed(room_name=room_name, client=client, since=since), list
            )
    except Exception:  # noqa: BLE001 - a line under a message is never worth failing the read
        return {}
    from mycelium_backend_client.models import VerifierFlagRead

    out: dict[str, list[str]] = {}
    for flag in flags:
        if isinstance(flag, VerifierFlagRead) and flag.state == "shown":
            out.setdefault(flag.message_id, []).append(flag.line)
    return out


def readable(message_type: str, content: str) -> str:
    """The words a person reads for a message, never a raw protocol record.

    A memory update or the end of a negotiation arrives as its whole envelope
    (``envelope_knowledge``, ``envelope_commit``), which printed as a screen of
    JSON. The line it carries is what's said; one with none is named plainly.
    """
    kind = frame_kind(message_type)
    if kind is None:
        return content
    try:
        frame = json_module.loads(content)
    except ValueError:
        return content
    if not isinstance(frame, dict):
        return content
    text = frame.get("content")
    if isinstance(text, str) and text.strip():
        return text
    envelope = envelope_of(frame)
    header = envelope.get("header") or {}
    if kind == "commit":
        outcome = header.get("subkind") or "ended"
        return f"Negotiation {outcome}."
    if kind == "knowledge":
        data = (envelope.get("payload") or {}).get("data") or {}
        return f"Memory updated: {data.get('key') or 'a memory'}."
    return f"({kind} record)"


def thread_tasks(config: MyceliumConfig, room_name: str) -> dict[str, tuple[str, str]]:
    """``{thread episode: (row key, title)}`` for every row on the room's board,
    so a message from a thread can say which task it's in. A namespace the hub
    can't list contributes nothing rather than failing the read."""
    from mycelium.board.model import EPISODE_FIELD, LIVE_NAMESPACES
    from mycelium.board.projection import project_items
    from mycelium_backend_client.api.memory import (
        list_memories_api_rooms_room_name_memory_get as list_api,
    )

    memories: list[dict] = []
    with _typed_client(config) as client:
        for namespace in LIVE_NAMESPACES:
            try:
                listed = answered(
                    list_api.sync_detailed(
                        room_name=room_name, client=client, prefix=f"{namespace}/", limit=1000
                    ),
                    list,
                )
            except Exception:  # noqa: BLE001 - a label is a nicety, never a failure
                continue
            memories += [m.to_dict() for m in listed]
    rows = project_items(
        episodes=[], memories=memories, agents=[], members=[], now=datetime.now(UTC)
    )
    return {
        str(row.text(EPISODE_FIELD)): (row.source.label, row.title)
        for row in rows
        if row.source.kind == "memory" and row.text(EPISODE_FIELD)
    }


#: Messages somebody said, drawn as boxes; anything else is a one-line record.
SAID_TYPES = frozenset({"broadcast", "direct", "announce", "delegate"})


#: Control characters, C0 and C1, except the tab and newline: an escape in a
#: message would move the cursor back over the gutter in a terminal.
_CONTROL = terminal.CONTROL


def plain(text: str) -> str:
    """``text`` on one line: no control characters, its whitespace (every
    kind of line break included) run together."""
    return " ".join(_CONTROL.sub("", text).split())


def reactions_line(reactions: Any) -> str:
    """The emoji on a message and who put each on: ``👍 @julia @lead   🎉 @lead``.

    Empty when there are none. Takes the read's ``reactions`` as the typed client
    gives them (objects) or as plain JSON (dicts)."""
    parts = []
    for r in reactions or []:
        emoji = r.get("emoji") if isinstance(r, dict) else getattr(r, "emoji", None)
        by = r.get("by") if isinstance(r, dict) else getattr(r, "by", None)
        if emoji and by:
            parts.append(" ".join([emoji, *(f"@{h}" for h in by)]))
    return "   ".join(parts)


def box(header: str, text: str, footer: str = "") -> list[str]:
    """``text`` as a box: the header, each line behind a ``│``, then the close.

    The same box the hub's wake draws (``wake_digest.box``): the gutter is on
    every line, every kind of line break starts a new one (U+2028 too), and
    control characters are dropped, so nothing a message says can pass for
    the frame around it, another message's header or a line of the CLI's own.
    """
    lines = [f"┌ {plain(header)}"]
    for line in text.splitlines() or [""]:
        line = _CONTROL.sub("", line.replace("\t", "    ")).rstrip()
        lines.append(f"│ {line}" if line.strip() else "│")
    lines.append(f"└ {plain(footer)}" if footer else "└")
    return lines


def read(
    config: MyceliumConfig,
    room_name: str,
    *,
    limit: int,
    sender: str | None = None,
    message_type: str | None = None,
    message_id: str | None = None,
    episode: str | None = None,
    since: datetime | None = None,
    before: datetime | None = None,
    label: str | None = None,
    empty_note: str | None = None,
    older_with: str | None = None,
    json_output: bool = False,
) -> None:
    """Print a channel's recent messages, newest first.

    Each message is a box, its text behind a ``│`` gutter, the way the hub's
    wake draws one; a record nobody said (a memory saved) is one quiet line.
    ``message_id`` reads one message, by the start of its id.

    With ``episode`` this is one thread's transcript and nothing else — the point
    of a thread being that the room stays legible while the argument happens
    somewhere a reader can still open.

    ``before`` is the backward cursor: a page defined by content rather than
    position, so walking back does not shift under messages arriving live.
    ``since`` bounds the other end. When the page is full and older messages
    exist, the footer names the command that reads the next page back
    (``older_with`` is that command's stem; the cursor is appended), and the
    JSON shape carries the same cursor as ``older_before``.
    """
    from mycelium.commands.room import _agent_owner_map
    from mycelium_backend_client.api.messages import (
        list_messages_api_rooms_room_name_messages_get as list_api,
    )
    from mycelium_backend_client.models import MessageListResponse
    from mycelium_backend_client.types import UNSET

    with _typed_client(config) as client:
        listed = answered(
            list_api.sync_detailed(
                room_name=room_name,
                client=client,
                limit=limit,
                sender=sender or UNSET,
                message_type=message_type or UNSET,
                episode=episode or UNSET,
                since=since or UNSET,
                before=before or UNSET,
                id=message_id or UNSET,
            ),
            MessageListResponse,
        )

    msgs = listed.messages
    # Newest first, so the last line is the oldest shown; ``total`` counts every
    # message the filters matched, so a total past the page means older ones exist.
    total = listed.total if msgs else 0
    older_before = msgs[-1].created_at.isoformat() if msgs and total > len(msgs) else None

    if json_output:
        payload: dict[str, Any] = listed.to_dict()
        payload["older_before"] = older_before
        terminal.echo(json_module.dumps(payload, indent=2, default=str))
        return

    where = label or room_name
    if not msgs:
        terminal.echo(f"  {where}: {empty_note or 'no messages'}")
        return

    plural = "message" if len(msgs) == 1 else "messages"
    owners = _agent_owner_map(room_name)
    # Reading the whole room, a message from a thread says which task it's in.
    from mycelium.message_format import is_room_episode

    threaded = episode is None and any(
        isinstance(m.episode, str) and m.episode and not is_room_episode(room_name, m.episode)
        for m in msgs
    )
    tasks = thread_tasks(config, room_name) if threaded else {}
    checks = _checks(config, room_name, since=msgs[-1].created_at)
    terminal.secho(f"\n  {where}  ", fg=typer.colors.CYAN, bold=True, nl=False)
    terminal.secho(f"({len(msgs)} {plural}, newest first)\n", fg=typer.colors.BRIGHT_BLACK)
    for m in msgs:
        stamp = m.created_at.strftime("%H:%M")
        rid = str(m.id)[:8]
        # Show the full message; this is the read-the-transcript command, so
        # never truncate.
        text = readable(str(m.message_type), m.content or "")
        if str(m.message_type) not in SAID_TYPES:
            # A memory saved, a negotiation ended: one quiet line, never a box,
            # so it can't be taken for something somebody said.
            first = next((ln for ln in text.splitlines() if ln.strip()), "")
            terminal.secho(f"  · {stamp}  {first}  {rid}\n", fg=typer.colors.BRIGHT_BLACK)
            continue
        owner = owners.get(m.sender_handle)
        name = who(m.sender_handle)
        header = name if name != m.sender_handle else f"@{m.sender_handle}"
        if owner:
            header += f" (owned by @{owner})"
        if m.recipient_handle:
            header += f" → @{m.recipient_handle}"
        if (
            threaded
            and isinstance(m.episode, str)
            and m.episode
            and not is_room_episode(room_name, m.episode)
        ):
            task = tasks.get(m.episode)
            header += (
                f' · in "{task[1]}"' if task else f" · in thread {m.episode.rsplit(':', 1)[-1]}"
            )
        header += f" · {stamp} · {rid}"
        if getattr(m, "edited_at", None):
            header += " · edited"
        lines = box(header, text)
        terminal.echo("\n".join(f"  {line}" for line in lines))
        reacted = reactions_line(getattr(m, "reactions", None))
        if reacted:
            terminal.echo(f"    {reacted}")
        for line in checks.get(str(m.id), []):
            terminal.secho(f"    ⚠ verifier: {line}", fg=typer.colors.YELLOW)
        terminal.echo()
    if older_before and older_with:
        remaining = total - len(msgs)
        terminal.secho(
            f"\n  {remaining} older · {older_with} --before {older_before}",
            fg=typer.colors.BRIGHT_BLACK,
        )
    terminal.echo()
