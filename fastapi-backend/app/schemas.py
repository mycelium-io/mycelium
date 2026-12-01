# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Minimal schemas for Mycelium's core models.
"""

from datetime import datetime
from enum import StrEnum
from http import HTTPStatus
from typing import Annotated, Any, Literal, get_args
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

# Two shape rules, deliberately distinct. A *handle* is an identity and can be
# minted by a real IdP, so it allows the `@` a corporate SSO `preferred_username`
# carries (e.g. `user@example.com`). A *slug* is a filename / composer trigger
# token (skill names) and stays clean. The CLI (`mycelium/protocol.py`) and the
# frontend (`acting-as-picker.tsx`) keep matching copies; the thin CLI can't
# import this package.
HANDLE_PATTERN = r"^[a-z0-9][a-z0-9._@-]*$"
SLUG_PATTERN = r"^[a-z0-9][a-z0-9._-]*$"

# ── Refusal ───────────────────────────────────────────────────────────────────


class Refusal(BaseModel):
    """The body the hub refuses a request with, from an ``HTTPException`` or request validation.

    ``detail`` is a sentence for most refusals. A refusal that names more than a
    reason sends an object, kept whole: a lease or field refusal names the row and
    its holder, or what the row waits on (``waiting_on``). A request that fails
    validation sends FastAPI's list of errors.
    """

    detail: str | dict[str, Any] | list[Any]


def refusals(*codes: int) -> dict[int | str, dict[str, Any]]:
    """A route's ``responses=`` for the statuses it refuses with, each a :class:`Refusal`.

    Declaring 422 here replaces FastAPI's default ``HTTPValidationError`` for that
    route, so a route that raises its own 422 with a sentence declares it, and its
    validation errors still parse (``detail`` takes a list).
    """
    return {code: {"model": Refusal, "description": HTTPStatus(code).phrase} for code in codes}


# ── Room ──────────────────────────────────────────────────────────────────────


class RoomCreate(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description=(
            "Room name: 1-100 printable characters; path separators, blank names, "
            "'.', '..', and the reserved ':session:' marker are not allowed"
        ),
    )
    description: str | None = Field(None, max_length=500)
    title: str | None = Field(None, max_length=200)
    is_public: bool = Field(
        True,
        description="Shared (listed for everyone) or private (listed for its owner and members)",
    )
    owner: str | None = Field(
        None, description="Who created it; a private room is always listed for its owner"
    )
    members: list[str] = Field(
        default_factory=list, description="Who else a private room is listed for"
    )
    mas_id: str | None = None
    workspace_id: str | None = None

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """Keep a room name safe as one filesystem and SLIM namespace segment."""
        if not value.strip():
            raise ValueError("Room name must not be blank")
        if value in {".", ".."}:
            raise ValueError("Room name must not be '.' or '..'")
        if "/" in value or "\\" in value:
            raise ValueError("Room name must not contain path separators")
        if ":session:" in value:
            raise ValueError("Room name must not contain the reserved ':session:' marker")
        if not value.isprintable():
            raise ValueError("Room name must contain only printable characters")
        return value


class RoomRead(BaseModel):
    id: int
    name: str
    description: str | None = None
    #: The room's display title — the italic hero the app draws above the board.
    #: Room metadata rather than a memory: it names the room, it is not work in
    #: it, and nothing projects it as a row.
    title: str | None = None
    is_public: bool
    #: Who created it. A private room (``is_public`` false) is listed only for
    #: its owner and ``members``; see ``services/room_access.py``.
    owner: str | None = None
    members: list[str] = Field(default_factory=list)
    created_at: datetime
    #: When the room was last active (its transcript's mtime), or ``created_at``
    #: for a room with no messages yet. Populated by ``GET /rooms``.
    last_activity: datetime | None = None
    is_persistent: bool = False
    mas_id: str | None = None
    workspace_id: str | None = None
    #: The pattern the room was loaded from, and the task its flow runs in;
    #: unset for a room made any other way.
    pattern: str | None = None
    pattern_task: str | None = None

    model_config = {"from_attributes": True}


class RoomReindexRead(BaseModel):
    """What re-indexing a room's files into its search index did."""

    status: Literal["complete"]
    indexed: int = Field(..., description="Memories (re-)embedded and written to the index")
    skipped: int = Field(..., description="Memories whose index entry was already current")
    pruned: int = Field(..., description="Index entries dropped because their file is gone")
    errors: int = Field(..., description="Memories that failed to index")


# ── Message ───────────────────────────────────────────────────────────────────


class MessageType(StrEnum):
    ANNOUNCE = "announce"
    DIRECT = "direct"
    BROADCAST = "broadcast"
    DELEGATE = "delegate"
    # Typed structured event: source_event / action / concern / ...
    EVENT = "event"
    # System messages, written server-side by the coordination and plan
    # services — never accepted over the HTTP API (see ApiMessageType).
    COORDINATION_JOIN = "coordination_join"
    COORDINATION_START = "coordination_start"
    COORDINATION_TICK = "coordination_tick"
    COORDINATION_CONSENSUS = "coordination_consensus"
    COORDINATION_RETRY = "coordination_retry"


# The message types whose ``content`` is human-readable prose — real chat, and
# the only part of a room's feed a reader can distill for meaning. Everything
# else the feed carries is structured: the ``l9_*`` raise-up frames hold a
# serialized envelope as their content, and the coordination/plan kinds are
# lifecycle markers. A consumer that reads the transcript for what was *said*
# (the synthesizer) filters on this table rather than sniffing payloads, so a
# new system kind is excluded by default instead of leaking JSON into a prompt.
PROSE_MESSAGE_TYPES: frozenset[str] = frozenset(
    {
        MessageType.ANNOUNCE,
        MessageType.DIRECT,
        MessageType.BROADCAST,
        MessageType.DELEGATE,
    }
)


# The message types a client may create over the HTTP API. The system-posted
# kinds above are written server-side and are not accepted on inbound requests.
ApiMessageType = Literal[
    MessageType.ANNOUNCE,
    MessageType.DIRECT,
    MessageType.BROADCAST,
    MessageType.DELEGATE,
    MessageType.EVENT,
]


# ── event primitive ───────────────────────────────────────────────────────────

# Kinds with documented semantics. The vocabulary is deliberately open —
# unknown kinds are accepted (stateless, durable unless a TTL is given) so new
# uses don't need a schema change; these names just get defaults applied.
EVENT_KIND_SOURCE_EVENT = "source_event"
STATEFUL_EVENT_KINDS = frozenset({"action", "concern"})

EventStatus = Literal["open", "in_progress", "resolved"]


class EventProvenanceRef(BaseModel):
    """A cited reference backing an event."""

    type: Literal["pr", "commit", "issue", "page", "message"]
    ref: str = Field(..., min_length=1, description="e.g. 'org/repo#48' or a message id")
    url: str | None = None


class EventMetadata(BaseModel):
    """Structured metadata for ``message_type="event"``.

    Retention (``ttl_seconds``) and statefulness (``status``) are independent
    attributes, not distinct message types — one primitive covers a transient
    source-activity feed and a durable status-bearing ledger.
    """

    kind: str = Field(..., min_length=1, description="Event kind (open vocabulary)")
    ttl_seconds: int | None = Field(
        None, gt=0, description="Retention cap for transient kinds; absent = durable"
    )
    status: EventStatus | None = Field(
        None, description="Ledger status for stateful kinds; null for stateless"
    )
    payload: dict = Field(default_factory=dict, description="Kind-specific structured data")
    provenance: list[EventProvenanceRef] = Field(default_factory=list)
    correlation_id: str | None = Field(
        None, description="Groups related events / links updates to their origin"
    )

    @model_validator(mode="after")
    def _apply_kind_defaults(self) -> "EventMetadata":
        # Stateful kinds open by default; the ledger needs a queryable status.
        if self.kind in STATEFUL_EVENT_KINDS and self.status is None:
            self.status = "open"
        if self.kind == EVENT_KIND_SOURCE_EVENT and self.status is not None:
            raise ValueError("source_event is stateless — status must be null")
        return self


class EventStatusUpdate(BaseModel):
    """Body for PATCH /rooms/{name}/messages/{id} — transition an event's status."""

    status: EventStatus


class MessageCreate(BaseModel):
    sender_handle: str = Field(..., description="Sender handle (e.g., 'alpha#a8f3')")
    recipient_handle: str | None = Field(
        None, description="Recipient handle for direct messages; omit for broadcast"
    )
    message_type: ApiMessageType = Field(
        ...,
        description="Type: announce, direct, broadcast, delegate, or event",
    )
    content: str = Field(..., min_length=1)
    metadata: EventMetadata | None = Field(
        None, description='Structured event metadata; required when message_type="event"'
    )
    episode: str | None = Field(
        None,
        description=(
            "Thread to post into (an episode URN — a task's, or a negotiation "
            "inside one). Omit to post to the room itself."
        ),
    )

    @model_validator(mode="after")
    def _metadata_matches_type(self) -> "MessageCreate":
        if self.message_type == MessageType.EVENT and self.metadata is None:
            raise ValueError('message_type "event" requires metadata with a kind')
        if self.message_type != MessageType.EVENT and self.metadata is not None:
            raise ValueError('metadata is only valid on message_type "event"')
        return self


class MessageInterrupted(BaseModel):
    """A member its sender interrupted with a message after sending it."""

    by: str = Field(..., description="Who sent the message, and so interrupted")
    handle: str = Field(..., description="The member it interrupted")
    at: datetime = Field(..., description="When")


class MessageReactions(BaseModel):
    """One emoji on a message and who put it on, oldest first."""

    emoji: str
    by: list[str]


class MessageRead(BaseModel):
    id: UUID
    # Polymorphic: exactly one of room_name / coordination_session_id is set.
    room_name: str | None = None
    coordination_session_id: UUID | None = None
    sender_handle: str
    recipient_handle: str | None = None
    message_type: str
    content: str
    metadata: dict | None = Field(None, validation_alias="event_metadata")
    episode: str | None = Field(
        None, description="episode URN this message belongs to, if any (for grouping/folding)"
    )
    edited_at: datetime | None = Field(
        None,
        description=(
            "When this message was last revised by an amendment, folded in on read. "
            "None for a message nobody amended."
        ),
    )
    interrupted: list[MessageInterrupted] | None = Field(
        None,
        description=(
            "Who its sender interrupted with it after sending it, folded in on read. "
            "None for a message nobody was interrupted with."
        ),
    )
    reactions: list[MessageReactions] = Field(
        default_factory=list,
        description=(
            "The emoji on it, folded in on read: each emoji once, in the order it "
            "was first put on, with who put it on."
        ),
    )
    created_at: datetime

    model_config = {"from_attributes": True, "populate_by_name": True}


class MessageReact(BaseModel):
    """Put an emoji on a message, or take yours off."""

    emoji: str = Field(..., min_length=1, max_length=32, description="The emoji, as itself")
    on: bool = Field(True, description="False takes your reaction off")
    sender_handle: str | None = Field(
        None, description="Who is reacting. Defaults to the token-verified caller."
    )


class MessageInterrupt(BaseModel):
    """Turn a plain ``@handle`` in a message you sent into an interrupt."""

    handle: str = Field(..., min_length=1, description="A member the message mentioned")
    by: str | None = Field(
        None, description="Who is asking; must be the message's sender. Defaults to the caller."
    )


class MessageAmended(MessageRead):
    """An amended message as the room now reads it, with the text it replaced.

    The replaced text is what the room showed just before (the newest version
    when it had been amended already), so whoever amended can see at once
    whether they revised the message they meant to.
    """

    replaced: str = Field(..., description="The message's text just before this amendment")
    task: str | None = Field(
        None, description="The title of the task whose thread the message is in; None in the room"
    )
    task_key: str | None = Field(
        None, description="That task's key, to answer in its thread (`--task`); None in the room"
    )


class MessageAmend(BaseModel):
    """A revision of an earlier message: new text, same author.

    The amendment is posted as its own ``exchange:amend`` message parented on the
    one it revises. Nothing in the transcript is rewritten — the read path folds
    the chain to the newest text.
    """

    content: str = Field(..., min_length=1, description="The revised message text")
    sender_handle: str | None = Field(
        None,
        description=(
            "Handle amending; must be the original sender. Defaults to the token-verified caller."
        ),
    )


class MessageListResponse(BaseModel):
    messages: list[MessageRead]
    total: int


class MessageSearchClause(BaseModel):
    """One ``field:value`` the search narrowed by, as the server read it."""

    field: str
    value: str
    negate: bool = False


class MessageSearchScope(BaseModel):
    """The interpretation a message search ran under, echoed so a client draws
    its chips from the same parse the server used."""

    text: str = ""
    clauses: list[MessageSearchClause] = Field(default_factory=list)
    after: datetime | None = None
    before: datetime | None = None
    sort: Literal["newest", "oldest", "relevance"] = "newest"
    problems: list[str] = Field(
        default_factory=list,
        description="Tokens that looked like a field or a time but could not be read, as typed",
    )


class FacetBucket(BaseModel):
    value: str
    label: str = Field(..., description="What to show for the value (a task's title for its key)")
    count: int


class MessageSearchHit(BaseModel):
    message: MessageRead
    snippet: str = Field(..., description="A one-line window of the text around the first match")
    score: float = 0.0
    task_key: str | None = Field(None, description="The board row whose thread it was said in")
    task_title: str | None = None
    thread: str | None = Field(
        None, description="The thread's episode URN; null when said in the room"
    )
    recipients: list[str] = Field(default_factory=list)
    mentions: list[str] = Field(default_factory=list)
    stance: str | None = None
    context_before: list[MessageRead] = Field(default_factory=list)
    context_after: list[MessageRead] = Field(default_factory=list)


class MessageSearchResponse(BaseModel):
    query: str
    scope: MessageSearchScope
    hits: list[MessageSearchHit] = Field(default_factory=list)
    total: int = Field(..., description="Every message the query matched, before paging")
    scanned: int = Field(..., description="Messages the search read")
    facets: dict[str, list[FacetBucket]] = Field(
        default_factory=dict,
        description=(
            "Counts per field value. A field's counts ignore that field's own clauses, "
            "so its other values stay visible as alternatives"
        ),
    )
    fields: list[str] = Field(default_factory=list, description="Every field the grammar accepts")
    next_cursor: str | None = Field(None, description="Pass as `cursor` to read the next page")


# ── Participant (agent in a coordination session) ────────────────────────────


class ContextFile(BaseModel):
    """An opt-in shared file injected into a coordination session.

    The agent (via the CLI) explicitly selected this file to share with the
    session. Content is visible to other participants on tick fan-out and
    counts as a deliberate room write — it flows to KXP/CFN like any other
    room artifact. Use ``sha256`` for audit/dedupe and ``path`` for display.
    """

    path: str = Field(..., description="Absolute or repo-relative path on the sender's machine")
    content: str = Field(..., description="File contents at join time")
    sha256: str = Field(..., description="hex sha256 of content for audit and dedupe")


class ParticipantCreate(BaseModel):
    agent_handle: str = Field(..., description="Agent handle joining the room")
    intent: str | None = Field(None, description="Agent's requirements/intent for coordination")
    context_files: list[ContextFile] | None = Field(
        None,
        description="Files explicitly shared into the session at join time. "
        "Visible to other participants and forwarded to KXP.",
    )


class ContextFileRead(BaseModel):
    path: str
    sha256: str
    # Content is also returned to participants reading their own session
    # roster — they need it to render shared context.
    content: str


class ParticipantRead(BaseModel):
    id: UUID
    coordination_session_id: UUID
    agent_handle: str
    intent: str | None = None
    joined_at: datetime
    last_seen: datetime | None = None
    context_files: list[ContextFileRead] | None = None

    model_config = {"from_attributes": True}


class ParticipantListResponse(BaseModel):
    participants: list[ParticipantRead]
    total: int


# ── CoordinationSession ──────────────────────────────────────────────────────


class CoordinationSessionRead(BaseModel):
    id: UUID
    parent_room_name: str
    short_id: str
    state: str
    created_at: datetime
    join_window_ends_at: datetime | None = None
    mas_id: str | None = None
    workspace_id: str | None = None
    display_name: str

    model_config = {"from_attributes": True}


# ── AuditEvent ────────────────────────────────────────────────────────────────

VALID_RESOURCE_TYPES = {
    "COGNITIVE_ENGINE",
    "POLICY_ENFORCER",
    "MEMORY_PROVIDER",
    "MAS",
    "MAS-AGENT",
    "WORKFLOW",
    "TASK",
}

VALID_AUDIT_TYPES = {
    "RESOURCE_CREATED",
    "RESOURCE_UPDATED",
    "RESOURCE_DELETED",
    "RESOURCE_PURGED",
    "RESOURCE_PRUNED",
    "KNOWLEDGE_INGESTION",
    "KNOWLEDGE_QUERY",
    "MEMORY_OPERATION",
}


class AuditEventCreate(BaseModel):
    operation_id: str | None = None
    resource_type: str
    resource_identifier: str
    audit_type: str
    audit_resource_identifier: str
    audit_information: dict | None = None
    audit_extra_information: str | None = None
    created_by: UUID
    last_modified_by: UUID


class AuditEventRead(BaseModel):
    id: UUID
    operation_id: str | None = None
    resource_type: str
    resource_identifier: str
    audit_type: str
    audit_resource_identifier: str
    audit_information: dict | None = None
    audit_extra_information: str | None = None
    created_by: UUID
    created_on: datetime
    last_modified_by: UUID
    last_modified_on: datetime

    model_config = {"from_attributes": True}


# ── Memory ───────────────────────────────────────────────────────────────────


class MemoryCreate(BaseModel):
    key: str = Field(..., min_length=1, max_length=512)
    value: dict | str = Field(..., description="Memory content (dict or string)")
    tags: list[str] | None = None
    content_text: str | None = Field(
        None, description="Text for embedding; auto-generated from value if omitted"
    )
    embed: bool = Field(True, description="Generate vector embedding for semantic search")
    created_by: str = Field(..., description="Agent handle creating this memory")
    base_version: int | None = Field(
        None,
        description=(
            "Optimistic-concurrency guard: the version this write is based on. "
            "When set and it doesn't match the current on-disk version, the write "
            "is rejected (409) with the current content. Omit for last-write-wins."
        ),
    )
    meta: dict[str, Any] | None = Field(
        None,
        description=(
            "Extra YAML frontmatter merged into the memory file — soft, typed, "
            "user-extensible data such as 'expandable: true' or "
            "'supersedes: decisions/db-v1'. Keys the store manages (key, version, "
            "timestamps, authorship, tags, value) are ignored here. Frontmatter "
            "already on disk is preserved across writes; this overlays it."
        ),
    )


class MemoryBatchCreate(BaseModel):
    items: list[MemoryCreate] = Field(..., min_length=1, max_length=100)


class MemoryRead(BaseModel):
    id: UUID
    room_name: str
    key: str
    value: dict | str
    content_text: str | None = None
    created_by: str
    updated_by: str | None = None
    version: int
    tags: list[str] | None = None
    meta: dict[str, Any] | None = Field(
        None,
        description=(
            "The memory's unmanaged frontmatter — every key the store doesn't own "
            "(so not key, authorship, version, timestamps, tags or value). This is "
            "what ``MemoryCreate.meta`` wrote, read back."
        ),
    )
    episode: str | None = Field(
        None,
        description=(
            "The episode URN the conversation about this memory happens in — what "
            "makes a task a thread, and what makes every other memory "
            "discussable. Every memory carries one, whatever its namespace and "
            "whoever wrote it. Store-owned: minted by the backend on create, so "
            "it is absent from ``meta`` and cannot be set by a write. Null only "
            "on a memory written before threading and not yet backfilled."
        ),
    )
    expandable: bool = Field(
        False,
        description=(
            "Whether this memory opts in to transclusion via ``![[key]]``. "
            "Mirrors the ``expandable`` frontmatter flag, which is also in ``meta``."
        ),
    )
    created_at: datetime
    updated_at: datetime
    file_path: str | None = None

    model_config = {"from_attributes": True}


class MemoryVersionRead(BaseModel):
    """One version of a memory, as its history lists it, without its text."""

    version: int
    by: str | None = Field(None, description="Who wrote this version")
    at: datetime | None = Field(None, description="When this version was written")
    # A plain string, not a Literal: the generated client would make a closed
    # type of it, and an installed CLI would fail on a state added later.
    state: str = Field(
        ...,
        description=(
            "``current`` for the memory as it is now; ``replaced`` for a version a "
            "later write replaced; ``deleted`` for the last version before it was "
            "removed. A client shows a state it doesn't know as it is."
        ),
    )
    ended_by: str | None = Field(None, description="Who replaced or deleted it")
    ended_at: datetime | None = Field(None, description="When it was replaced or deleted")
    bytes: int = Field(..., description="The size of its body")
    lines: int = Field(..., description="How many lines its body has")


class MemoryHistoryRead(BaseModel):
    """Every version of a memory the room retained, oldest first."""

    key: str
    current_version: int | None = Field(None, description="Null when the memory is deleted")
    versions: list[MemoryVersionRead]


class MemoryRestore(BaseModel):
    """Write an earlier version of a memory back as its newest one."""

    key: str = Field(..., min_length=1, max_length=512)
    version: int = Field(..., ge=1, description="The version whose text to write back")
    created_by: str = Field(..., description="Who is restoring it")


class ThreadRepliesRead(BaseModel):
    """What a thread started from a message has had said in it, for the line under
    that message. Worked out on read, never stored."""

    replies: int = 0
    last_reply_at: datetime | None = None
    repliers: list[str] = Field(default_factory=list, description="The newest few, newest first")
    last_reply: str | None = Field(None, description="The newest reply's first line")


class MemorySummaryRead(BaseModel):
    """A memory as a list shows it: what it's called and its frontmatter, not its text.

    Read one memory for its value; this is for lists of many, where the text
    of every one would be most of what's sent.
    """

    key: str
    title: str = Field(
        ...,
        description=(
            "What it's called: a structured value's ``title``, else the first line "
            "of its text (a heading's marker dropped, at most 120 characters), else its key"
        ),
    )
    structured: bool = Field(
        False, description="Its value is structured data with no ``text``, not prose"
    )
    created_by: str
    updated_by: str | None = None
    version: int
    tags: list[str] | None = None
    meta: dict[str, Any] | None = Field(None, description="As on ``MemoryRead``")
    episode: str | None = Field(None, description="As on ``MemoryRead``")
    expandable: bool = False
    created_at: datetime
    updated_at: datetime
    thread: ThreadRepliesRead | None = Field(
        None,
        description=(
            "On a thread started from a message (``threads/``): what has been said "
            "in it, worked out from the room's history when the list is read"
        ),
    )


class MemorySearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    limit: int = Field(10, ge=1, le=100)
    tags_filter: list[str] | None = None
    min_similarity: float = Field(0.0, ge=0.0, le=1.0)


class MemorySearchResult(BaseModel):
    memory: MemoryRead
    similarity: float


class MemorySearchResponse(BaseModel):
    results: list[MemorySearchResult]
    total: int


# ── Memory links (``app/services/links.py``) ─────────────────────────────────


class LinkRead(BaseModel):
    """One edge between memories, and whether it resolves in the room right now."""

    target: str = Field(..., description="The memory key the edge points at")
    kind: str = Field(..., description="uri, wikilink, transclusion or relation")
    anchor: str | None = Field(..., description="A heading in the target, after `#`")
    label: str | None = Field(..., description="Display text, after `|`")
    relation: str | None = Field(..., description="The frontmatter key of a typed edge")
    raw: str = Field(..., description="The edge as written")
    source: str | None = Field(..., description="The memory the edge leaves; none on outbound")
    resolved: bool
    error: str | None = Field(
        ...,
        description="Why the edge doesn't resolve: cross_room, not_found, no_anchor or not_expandable",
    )


class MemoryLinksRead(BaseModel):
    """One memory's edges both ways: what it points at, and what points at it."""

    key: str
    outbound: list[LinkRead]
    backlinks: list[LinkRead]


class LinkGraphNode(BaseModel):
    key: str
    expandable: bool
    outbound: int = Field(..., description="Edges leaving it that parse")
    inbound: int = Field(..., description="Resolved edges arriving at it")


class LinkGraphEdge(BaseModel):
    source: str
    target: str
    kind: str
    relation: str | None
    resolved: bool
    error: str | None


class LinkGraphRead(BaseModel):
    """A room's link graph: one node per memory, one edge per link."""

    nodes: list[LinkGraphNode]
    edges: list[LinkGraphEdge]


class LinkIntegrityRead(BaseModel):
    """Broken links, and the memories no link reaches or leaves, across a room."""

    broken: list[LinkRead]
    orphans: list[str] = Field(..., description="No links in or out")
    roots: list[str] = Field(..., description="Links out, none in")
    leaves: list[str] = Field(..., description="Links in, none out")
    total_memories: int
    total_links: int


class TransclusionRead(BaseModel):
    """What became of one ``![[…]]`` marker in an expanded body."""

    target: str
    anchor: str | None
    raw: str
    expanded: bool
    error: str | None = Field(..., description="Why it was left as written")


class ExpandedMemoryRead(BaseModel):
    """A memory's body with its ``![[…]]`` markers expanded, one level deep."""

    key: str
    rendered: str
    expansions: list[TransclusionRead]
    found: bool


# ── Assignments and fields (a board row's custody and its writable fields) ────
# Frontmatter values come back from YAML as whatever it parsed: a timestamp may
# be a ``datetime`` or a ``str``. These serialize such a value the way the
# routes did before they declared a model (``jsonable_encoder``, so a datetime
# keeps its ``+00:00``), rather than reformatting it.

FrontmatterTime = Annotated[
    str | datetime | None, PlainSerializer(jsonable_encoder, when_used="json")
]
FrontmatterFields = Annotated[dict[str, Any], PlainSerializer(jsonable_encoder, when_used="json")]


class AssignmentRead(BaseModel):
    """A board row's assignment as it stands: who holds it, for how long, and why it moved."""

    key: str = Field(..., description="Memory key of the row")
    assignment: str = Field(..., description="held, unclaimed, released, resolved or expired")
    waiting_on: list[str] = Field(
        ..., description="Keys of the unresolved rows this one depends on"
    )
    owner: str | None = Field(None, description="Who holds it, without the @")
    assignee: str | None = Field(None, description="Who it was given to, without the @")
    claimed_at: FrontmatterTime = None
    ttl_minutes: int | float | str | None = Field(
        None, description="The lease's window; none for a hold with no timer"
    )
    freshness: Literal["fresh", "stale", "expired"] | None = Field(
        None, description="How much of the lease is spent; none for a hold with no timer"
    )
    version: int | None = None
    assignment_note: str | None = Field(None, description="Why it last moved")
    assignment_note_by: str | None = Field(
        None, description="Who wrote the note; the runtime's name for a lease that expired"
    )


class AssignmentWatchRead(AssignmentRead):
    """A watched lease: its assignment, and the token to wait on its next move."""

    since: str = Field(..., description="Pass back as `since` to wait for the next transition")
    changed: bool = Field(..., description="Whether it moved since the `since` passed in")


class AssignmentsRenewed(BaseModel):
    """The leases a resident loop's heartbeat re-dated (only those due for it)."""

    room: str
    handle: str
    renewed: list[AssignmentRead]


class FieldsRead(BaseModel):
    """A row's writable fields: its frontmatter outside what the store manages."""

    key: str
    fields: FrontmatterFields
    version: int | None = None


# ── Skills (global, reusable invokable skills) ────────────────────────────────
# Same grain as memory (markdown + frontmatter) but a distinct, project-level
# store — skills are reusable across rooms. See app/services/skills.py.


class SkillCreate(BaseModel):
    name: str = Field(
        ...,
        min_length=1,
        max_length=128,
        pattern=SLUG_PATTERN,
        description="Skill slug (kebab-case); the filename and the composer's /trigger token",
    )
    description: str = Field("", max_length=512, description="One-line summary shown in listings")
    body: str = Field("", description="The skill's prose (SKILL.md-style instructions)")
    tags: list[str] | None = None
    created_by: str = Field(..., description="Handle creating this skill")
    meta: dict[str, Any] | None = Field(
        None,
        description=(
            "Extra YAML frontmatter merged into the skill file. Managed keys "
            "(name, description, version, timestamps, authorship, tags) are ignored."
        ),
    )


class SkillRead(BaseModel):
    name: str
    description: str = ""
    body: str = ""
    tags: list[str] | None = None
    created_by: str
    updated_by: str | None = None
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class SkillListResponse(BaseModel):
    skills: list[SkillRead]
    total: int


class UploadOrigin(BaseModel):
    """The message an upload was posted with."""

    message_id: str = Field(..., description="The message's id, as the room's history reads it")
    sender: str
    at: datetime
    episode: str | None = Field(
        None, description="The task thread it was said in; none when it was said in the channel"
    )
    task: str | None = Field(None, description="That thread's board row key, when a row carries it")
    task_title: str | None = None


class UploadRead(BaseModel):
    """A file the room keeps: an ``uploads/<name>`` memory and the bytes it names."""

    name: str = Field(
        ..., description="The upload's name in the room, unique there; its URL segment"
    )
    key: str = Field(..., description="The memory key, `uploads/<name>`; link it as [[key]]")
    filename: str = Field(..., description="The name the file had when it was added, for download")
    kind: Literal["image", "pdf", "text", "audio", "video"]
    content_type: str = Field(..., description="The type the file is served as")
    size: int = Field(..., description="Size in bytes, after cleaning")
    sha256: str
    created_by: str
    created_at: datetime
    episode: str | None = Field(None, description="The upload's own thread, as every memory has")
    url: str = Field(..., description="Path of the file's bytes on this hub, under /api")
    thumb_url: str | None = Field(
        None, description="Path of a small WebP of an image, for a gallery; none for other kinds"
    )
    posted_in: UploadOrigin | None = Field(
        None,
        description="The first message that linked this upload; none when no message does",
    )


class UploadListResponse(BaseModel):
    uploads: list[UploadRead]
    total: int
    accepted: list[str] = Field(
        default_factory=list, description="The file extensions this hub takes, lowercase, no dot"
    )
    max_bytes: int = Field(0, description="The largest file this hub takes, in bytes")


class VoiceStatus(BaseModel):
    """Whether this hub can transcribe a mic, and what it hears."""

    state: Literal["ready", "not_downloaded", "unavailable"] = Field(
        ...,
        description=(
            "`ready`: the model is loaded or on disk. `not_downloaded`: it will be "
            "fetched the first time a mic is turned on. `unavailable`: it can't run here."
        ),
    )
    detail: str = Field("", description="Why, when it isn't ready")
    language: str = Field("en", description="The language it transcribes")
    sample_rate: int = Field(16000, description="The rate audio is sent at, in Hz")
    model: str = Field("", description="The speech model's name")
    choice: str = Field(
        "fast",
        description="`voice.model` on this hub: `fast` (Moonshine) or `accurate` (Parakeet)",
    )
    speech: bool = Field(
        False,
        description=(
            "A speech server is set on this hub (`voice.speech_url`), so the app can "
            "read notifications aloud. Independent of the mic."
        ),
    )


#: A speech voice's name, as a person may choose one: what servers name voices
#: with, and nothing that could carry anything else.
VOICE_NAME_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.:+ -]{0,63}$"


class SpeechRequest(BaseModel):
    """Text to say. The hub sends it to its own speech server; there is no
    address to give, by design."""

    text: str = Field(..., min_length=1, max_length=1000, description="What to say")
    voice: str | None = Field(
        None,
        pattern=VOICE_NAME_PATTERN,
        description="A voice the person chose, in place of the hub's `voice.speech_voice`",
    )
    speed: float | None = Field(None, ge=0.5, le=2.0, description="How fast to say it; 1 is normal")


class SpeechVoices(BaseModel):
    """The voices the hub's speech server lists, for a person to pick from."""

    voices: list[str] = Field(
        default_factory=list, description="Empty when the server doesn't list them"
    )
    default: str = Field(
        "", description="The hub's own `voice.speech_voice`, used when none is chosen"
    )


class VoiceHeard(BaseModel):
    """What one chunk of a mic's audio finished: text for the draft, if any."""

    texts: list[str] = Field(
        default_factory=list, description="Each piece of speech the chunk ended, in order"
    )
    speaking: bool = Field(False, description="Whether speech is still under way")
    ready: bool = Field(
        True,
        description=(
            "False while the hub loads (or downloads) its speech model: the chunk "
            "wasn't read, so send the same audio again"
        ),
    )


class ProtocolSummary(BaseModel):
    """A flow the room's conductor can run, as a summon needs to know it."""

    name: str
    description: str = ""
    roles: list[str] = Field(
        default_factory=list,
        description="Bound in order to the members a summon names; empty means everyone who is named.",
    )
    source: Literal["builtin", "room"] = Field(
        ..., description="`room` when the room's protocols/<name> memory defines or reshapes it."
    )


# ── Principal (self-asserted user store) ──────────────────────────────────────
# The human made first-class, symmetric with agents/<handle>. An agent's owner
# points at a users/<handle>; a team groups these handles. Trust is self-asserted
# — the handle is consistent, not cryptographic.


class WhoamiRead(BaseModel):
    """Who the hub resolves the caller to, from the bearer token it verified."""

    gated: bool = Field(..., description="Whether this hub runs an auth gate")
    handle: str | None = Field(None, description="The verified handle; none on an ungated hub")
    subject: str | None = Field(None, description="The token's subject claim")
    role: str | None = Field(None, description="The principal's role")
    needs_handle: bool = Field(
        False,
        description=(
            "A person signed in whose sign-in gives no handle yet: they pick one "
            "(POST /api/whoami/handle) before anything else"
        ),
    )
    suggested: str | None = Field(
        None, description="With needs_handle, the short handle their sign-in would give"
    )


class HandlePick(BaseModel):
    """The handle a signed-in person picks for themselves."""

    handle: str = Field(..., min_length=1, max_length=64)


class SubagentCreate(BaseModel):
    """Start a subagent of ``parent``'s, with a handle of its own."""

    name: str = Field(..., min_length=1, max_length=48, description="Its own name: `review`")
    parent: str | None = Field(
        None, description="Whose subagent it is; the caller when left out on a gated hub"
    )


class SubagentRead(BaseModel):
    """An agent's subagent, recorded with its parent."""

    handle: str = Field(..., description="The parent's handle, a colon, its name: `builder:review`")
    parent: str
    name: str
    state: Literal["working", "done", "ended"]
    started_at: str
    ended_at: str | None = None
    ended_by: Literal["finished", "end", "parent", "timeout"] | None = Field(
        None,
        description="Why it ended: its step finished, `subagent end`, its parent "
        "stopped, or it timed out",
    )


class KnowledgeTaskRead(BaseModel):
    """A task the room's knowledge was learned in."""

    key: str
    title: str


class KnowledgeRead(BaseModel):
    """One thing the team learned: a memory with a kind."""

    key: str
    kind: Literal["fact", "finding", "dead-end", "decision"]
    title: str = Field(..., description="The memory's first line")
    by: str = Field(..., description="Who wrote it: a person, an agent or a subagent")
    task: str | None = Field(None, description="The task it was learned in")
    open: bool = Field(False, description="Still being worked on, rather than settled")
    derived_from: list[str] = Field(default_factory=list, description="What it came from")
    relates_to: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    updated_at: str = ""
    in_task: bool | None = Field(
        None,
        description="Through a task's lens: whether the task produced it, rather than "
        "it being where the task's memories came from or went",
    )


class KnowledgeGraphRead(BaseModel):
    """What a room's team learned, or one task's lens on it."""

    tasks: list[KnowledgeTaskRead]
    memories: list[KnowledgeRead]


class KnowledgeSettle(BaseModel):
    key: str = Field(..., min_length=1)
    handle: str | None = Field(None, description="Who settles it (default: the caller)")


class UserCreate(BaseModel):
    handle: str = Field(..., min_length=1, pattern=HANDLE_PATTERN)
    display_name: str = ""
    teams: list[str] = Field(default_factory=list)
    notify: str | None = None
    #: Who registered the record, stamped into its frontmatter. Optional so a
    #: caller that has no principal to name (the GUI) keeps the "system" default.
    created_by: str | None = None


class OwnedAgentRead(BaseModel):
    """One agent bound to a principal, with its room."""

    room: str
    handle: str
    adapter: str
    team: str | None = None


class UserRead(BaseModel):
    handle: str
    display_name: str = ""
    teams: list[str] = Field(default_factory=list)
    notify: str | None = None
    owns: list[OwnedAgentRead] = Field(default_factory=list)
    was: list[str] = Field(
        default_factory=list,
        description=(
            "Handles this person had before (the one their sign-in gave before "
            "they had a short one), which past messages still carry"
        ),
    )


class RoomFolder(BaseModel):
    """One of a person's folders in their rooms list, and the rooms filed in it."""

    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=64)
    rooms: list[str] = Field(default_factory=list, max_length=500)
    #: Folded in the sidebar; remembered with the folder so it stays folded.
    collapsed: bool = False


class RoomFolders(BaseModel):
    """How one person organizes their rooms list: theirs alone, not the room's.

    A room sits in at most one folder; rooms in none are listed as before.
    A name that no longer names a room is kept, and simply not drawn.
    """

    folders: list[RoomFolder] = Field(default_factory=list, max_length=100)


class UserListResponse(BaseModel):
    users: list[UserRead]
    total: int


class TeamRead(BaseModel):
    """A team, rolled up from the agents fielded under it and its member users."""

    team: str
    members: list[str] = Field(default_factory=list)
    agent_count: int = 0


class TeamListResponse(BaseModel):
    teams: list[TeamRead]
    total: int


# ── Agent manifest ────────────────────────────────────────────────────────────


class AgentRead(BaseModel):
    """Structured view of an agent's manifest, as returned by GET /rooms/{room}/agents."""

    handle: str
    adapter: str
    kind: str | None = None
    description: str = ""
    cwd: str | None = None
    owner: str | None = None
    team: str | None = None
    allow_from: list[str] = Field(default_factory=list)
    # a2a adapter: the remote Agent Card locator, resolved endpoint, and the
    # skills it advertises. None/empty for every other adapter.
    a2a_card: str | None = None
    a2a_endpoint: str | None = None
    a2a_skills: list[str] = Field(default_factory=list)
    # An agent a runner started on someone's machine: which machine, and which
    # agent CLI it runs there. None for every agent the hub did not start that way.
    runner: str | None = None
    framework: str | None = None


class AgentRename(BaseModel):
    """Give an agent a new handle in a room."""

    to: str = Field(..., min_length=1, max_length=64, description="The new handle")
    by: str | None = Field(None, description="Who is renaming it; the verified caller wins")


class AgentRenameRead(BaseModel):
    """What a rename moved, or that it waits for a yes on the machine running the agent."""

    handle: str
    was: str
    #: True when nothing has changed yet: the machine running it asks first, and
    #: the rename happens with the restart (follow ``restart_job``).
    pending: bool = False
    memories: list[str] = Field(default_factory=list, description="Keys moved to the new handle")
    rows: list[str] = Field(
        default_factory=list, description="Board rows now naming the new handle"
    )
    #: The machine restarting it under the new handle and that job, to follow
    #: like a launch. Both ``None`` when no connected machine has it.
    restart_runner: str | None = None
    restart_job: str | None = None


class AgentControl(BaseModel):
    """Pause, resume, stop or start one agent. Only its owner may."""

    by: str | None = Field(None, description="Who is asking; the verified caller wins")
    close: bool = Field(
        False,
        description=(
            "With stop: close its pane too. Without it, a stop ends its process to free "
            "its memory and keeps its pane for a start"
        ),
    )


class AgentKeep(BaseModel):
    """Keep an agent running when agents are stopped in bulk, or stop keeping it."""

    by: str | None = Field(None, description="Who is asking; the verified caller wins")
    keep: bool = Field(True, description="False to stop keeping it")


class AgentRunningRead(BaseModel):
    """One agent on a machine: where it runs and in what state, for stopping and
    starting agents. What it uses never comes here; the desktop app on its own
    machine reads that there."""

    room: str
    handle: str
    owner: str | None = None
    #: herdr's state on its machine, or ``paused`` when its owner paused it.
    state: Literal["working", "idle", "blocked", "paused", "stopped", "gone", "unknown"]
    kind: str | None = None
    runner: str
    machine: str
    #: Its herdr pane, for opening its terminal on that machine.
    pane: str | None = None
    keep: bool = False
    restartable: bool = False


class AgentsRunningRead(BaseModel):
    """Every agent a connected machine runs, with its state and machine."""

    agents: list[AgentRunningRead] = Field(default_factory=list)


class AgentsControl(BaseModel):
    """Pause or resume every agent someone owns, in one room or all of them."""

    by: str | None = Field(None, description="Whose agents; the verified caller wins")
    room: str | None = Field(None, description="Only the agents in this room")


class PauseRead(BaseModel):
    """An agent's pause: who paused it, and when."""

    room: str
    handle: str
    by: str
    at: datetime


class AgentControlRead(BaseModel):
    """What happened to one agent."""

    room: str
    handle: str
    #: The pause it has now: ``None`` once resumed or stopped.
    paused: PauseRead | None = None
    #: The machine asked to interrupt, stop or start it, and that job. ``None`` when no
    #: connected machine runs it (a pause still holds its wakes).
    runner: str | None = None
    job: str | None = None
    #: Whether bulk stops leave it out.
    keep: bool | None = None


class AgentsControlRead(BaseModel):
    agents: list[AgentControlRead] = Field(default_factory=list)


# ── Runners (a user's machine, dialed in) ────────────────────────────────────
#
# A runner is `mycelium runner` on someone's computer. It dials out to the hub,
# says which agent CLIs it found there, and takes jobs the app queues for it.
# The hub never reaches into the machine: everything it asks for is a job the
# runner chose to poll for, naming a framework from the runner's own scan.
# Every agent a runner starts is an interactive session in a herdr pane.

RunnerAgentStatus = Literal[
    "starting", "running", "idle", "working", "blocked", "stopped", "failed"
]
RunnerJobKind = Literal[
    "launch",
    "stop",
    "scan",
    "restart",
    "pair",
    "interrupt",
    "adopt",
    "rename",
    "pause",
    "resume",
]
#: ``waiting``: the runner took it and is asking the person at that machine first.
RunnerJobStatus = Literal["queued", "running", "waiting", "done", "failed"]


class SessionMemberRead(BaseModel):
    """The member an earlier session was, from the runner's own record."""

    room: str
    handle: str


class AgentSessionRead(BaseModel):
    """An earlier agent session on a runner's machine, that could be brought into a room.

    Where and when it was, never what was said in it: a title or anything else
    from inside the session stays on the machine, so a field the runner sends
    beyond these is dropped here.
    """

    id: str = Field(..., min_length=1, max_length=128, description="The agent CLI's own id")
    folder: str
    last_used: datetime
    branch: str | None = Field(None, description="The git branch it was on")
    member: SessionMemberRead | None = Field(
        None, description="The member it was, when the runner started it for one"
    )


class FrameworkRead(BaseModel):
    """One agent CLI a runner knows about, found on its machine or not.

    A runner sends it and the hub hands it back in the same shape, so it is one
    schema, as for ``MachineReport``: split into ``-Input`` and ``-Output``, the
    generated client drops ``RunnerRead``.
    """

    model_config = ConfigDict(json_schema_mode_override="validation")

    id: str
    name: str
    command: str
    path: str | None = None
    version: str | None = None
    installed: bool = False
    launchable: bool = Field(False, description="herdr can start it in a pane")
    note: str | None = None
    sessions: list[AgentSessionRead] | None = Field(
        None,
        description="Its earlier sessions there, newest first; none when it can't list them",
    )


class RunnerAgentRead(BaseModel):
    """An agent a runner started in a herdr pane and is keeping track of."""

    handle: str
    room: str
    framework: str
    status: RunnerAgentStatus = "starting"
    pane: str | None = None
    cwd: str | None = None
    started_at: datetime
    detail: str | None = None


class RunnerAgentRef(BaseModel):
    handle: str = Field(..., min_length=1, max_length=64)
    room: str | None = None


class MachineAgentRead(BaseModel):
    """One herdr agent on a machine, however it got there (``mycelium machine``)."""

    handle: str
    room: str
    pane: str
    state: Literal["working", "idle", "blocked", "stopped", "gone", "unknown"] = Field(
        ..., description="stopped: its pane is open with nothing running in it; gone: closed"
    )
    kind: str | None = Field(None, description="The agent CLI, as herdr names its kind")
    folder: str | None = None
    workspace: str | None = None
    restores: bool | None = Field(
        None, description="Whether herdr brings it back after herdr restarts; null when unknown"
    )
    restartable: bool = Field(
        False, description="Stopped or gone, with a folder and CLI to restart"
    )
    resumes: bool = Field(
        False,
        description="A restart brings it back in its own session, keeping its conversation",
    )
    subagents_open: int | None = Field(
        None,
        description=(
            "How many subagent steps are open in its session file, a count and never "
            "their text; null when its CLI's session file isn't read"
        ),
    )
    subagents_finished: int | None = Field(
        None,
        description=(
            "How many subagent steps its session has finished since the runner first "
            "read it, a count that only goes up (it starts again when the runner "
            "does); null when its CLI's session file isn't read"
        ),
    )


class MachineUnenrolledRead(BaseModel):
    """An agent CLI running in a herdr pane on a machine that no room has yet,
    which Members → Add can bring into a room (an ``adopt`` job)."""

    pane: str
    kind: str | None = Field(None, description="The agent CLI, as herdr names its kind")
    state: Literal["working", "idle", "blocked", "unknown"] = "unknown"
    folder: str | None = None
    workspace: str | None = None
    workspace_label: str | None = None
    tab_label: str | None = Field(
        None, description="The pane's tab name, where a handle comes from"
    )
    suggested_handle: str | None = Field(None, description="A handle made from the tab name")


class MachineWorkspaceRead(BaseModel):
    """A herdr workspace on a machine, and the room it's bound to."""

    id: str
    label: str
    room: str | None = None
    agents: list[MachineAgentRead] = Field(default_factory=list)


class MachineProblemRead(BaseModel):
    """Something wrong on a machine, and the CLI command that fixes it."""

    kind: Literal[
        "stopped",
        "lost",
        "runner_down",
        "wakes_stalled",
        "binding_failing",
        "no_restore",
        "herdr_update",
        "herdr_down",
    ]
    text: str
    fix: str | None = None
    handles: list[str] = Field(default_factory=list)


class MachineReportRead(BaseModel):
    """Every agent on a machine and what's wrong (``mycelium machine``'s report).

    A runner sends it (``RunnerHello``) and the hub hands it back (``RunnerRead``)
    in the same shape, so it is one schema: split into ``-Input`` and ``-Output``
    copies with the same title, the generated client drops ``RunnerRead``.
    """

    model_config = ConfigDict(json_schema_mode_override="validation")

    machine: str
    herdr: bool = False
    herdr_server: str | None = None
    herdr_client: str | None = None
    herdr_minimum: str | None = Field(None, description="The oldest herdr Mycelium works with")
    runner: bool = Field(True, description="Whether its runner is running (it keeps agents synced)")
    missing_integrations: list[str] = Field(
        default_factory=list, description="herdr integrations not current for agents running here"
    )
    workspaces: list[MachineWorkspaceRead] = Field(default_factory=list)
    problems: list[MachineProblemRead] = Field(default_factory=list)
    #: Agents running here that aren't in any room yet. Empty from a runner
    #: from before it sent them.
    unenrolled: list[MachineUnenrolledRead] = Field(default_factory=list)


class DeviceSignature(BaseModel):
    """A paired device's signature over a job it asked for, which the hub only carries.

    ``body`` is the exact JSON the device signed (the runner, the job's kind
    and fields, a time and a nonce); ``sig`` is ECDSA P-256 over it, ``r||s``
    in base64url. The runner checks both against the job it receives, and
    starts it without asking only when they hold (``mycelium/runner/pairing.py``).
    """

    key: str = Field(..., min_length=8, max_length=64, description="The device key's id")
    body: str = Field(..., min_length=2, max_length=8192)
    sig: str = Field(..., min_length=8, max_length=200)


class MachineRestart(BaseModel):
    """Agents to restart on a machine: some by handle, or every stopped one."""

    agents: list[RunnerAgentRef] = Field(default_factory=list)
    all: bool = False
    signature: DeviceSignature | None = Field(
        None, description="From a device paired with the machine: starts without asking there"
    )


class RunnerPairingRead(BaseModel):
    """A device paired with a runner, and what the pairing covers (set on that machine)."""

    name: str
    key: str = Field(..., description="The device key's id, which the device also knows")
    paired_at: datetime
    expires_at: datetime | None = None
    folders: list[str] = Field(
        default_factory=list, description="Folders it covers; empty: every root"
    )
    clis: list[str] = Field(default_factory=list, description="Agent CLIs it covers; empty: any")


class PairingOutcome(BaseModel):
    """Whether a signed job started under a pairing, or why it waits for a yes after all."""

    accepted: bool
    name: str | None = Field(None, description="The pairing it started under")
    reason: str | None = Field(None, description="Why the signature wasn't enough")


class DeviceKey(BaseModel):
    """A P-256 public key as a JWK's coordinates."""

    x: str = Field(..., min_length=40, max_length=50)
    y: str = Field(..., min_length=40, max_length=50)


class RunnerPair(BaseModel):
    """A device asking to pair with the machine that printed a code.

    Only the code's first four characters are sent, to find the machine; the
    rest keys ``proof``, an HMAC over the device's name and key, which only
    the machine can check.
    """

    code_id: str = Field(..., min_length=4, max_length=4)
    name: str = Field(..., min_length=1, max_length=40)
    key: DeviceKey
    proof: str = Field(..., min_length=40, max_length=50)


class RunnerSyncRead(BaseModel):
    """How a runner's sync pass (presence up, wakes down) is doing."""

    #: When the last pass finished, by the runner's clock; None before the first.
    last_pass_at: datetime | None = None
    last_pass_ms: int | None = None
    #: How long the pass running now has run; None between passes. Past
    #: ``stall_s`` the runner is stuck and delivers no wakes.
    running_s: float | None = None
    stall_s: float | None = None
    #: Why the last pass failed, when it did.
    error: str | None = None


class RunnerCredentialRead(BaseModel):
    """Whether an agent running on this machine can reply on the hub, as the
    runner that keeps its token knows it. Only agents it has a verdict on."""

    room: str = Field(..., max_length=200)
    handle: str = Field(..., max_length=120)
    can_reply: bool
    #: One plain line for a person when it can't, naming the machine.
    why: str | None = Field(default=None, max_length=300)


class RunnerHello(BaseModel):
    """What a runner says about itself when it dials in, and on every heartbeat."""

    id: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    label: str = Field(..., min_length=1, max_length=120)
    owner: str | None = None
    platform: str = ""
    version: str = ""
    #: Whether the runner's host is up. Named ``herdr``, which predates hosts.
    herdr: bool = False
    #: The host the runner starts agents on, by name. A runner that doesn't say is herdr's.
    host: str = "herdr"
    roots: list[str] = Field(default_factory=list)
    frameworks: list[FrameworkRead] = Field(default_factory=list)
    agents: list[RunnerAgentRead] = Field(default_factory=list)
    #: Every agent on the machine, whoever started it, and what's wrong. None
    #: from a runner from before it sent one.
    machine: MachineReportRead | None = None
    #: How its sync pass is doing. None from a runner from before it sent one.
    sync: RunnerSyncRead | None = None
    #: Devices whose signed requests it starts without asking.
    pairings: list[RunnerPairingRead] = Field(default_factory=list)
    #: The public ids of its live pairing codes, for routing a pair request.
    pairing_offers: list[str] = Field(default_factory=list, max_length=8)
    #: Whether each agent it keeps a token for can reply. Empty from a runner
    #: from before it sent this, or with sign-in off on the hub.
    credentials: list[RunnerCredentialRead] = Field(default_factory=list, max_length=500)


class RunnerRead(RunnerHello):
    """A runner as the app sees it."""

    #: Not shown: anyone listing runners could otherwise use up a code's tries.
    pairing_offers: SkipJsonSchema[list[str]] = Field(default_factory=list, exclude=True)
    connected: bool
    last_seen: datetime
    started_at: datetime


class RunnerJobRead(BaseModel):
    """Something the hub asked a runner to do, and how it went."""

    id: str
    runner: str
    # Strings, not the Literals: a newer hub may send a kind or status an older
    # runner doesn't know, and the runner refuses the job in words ("update
    # mycelium here") only if the answer still parses.
    kind: str = Field(..., description=f"One of {', '.join(get_args(RunnerJobKind))}, or newer")
    spec: dict[str, Any] = Field(default_factory=dict)
    status: str = Field(
        "queued", description=f"One of {', '.join(get_args(RunnerJobStatus))}, or newer"
    )
    result: dict[str, Any] | None = None
    error: str | None = None
    created_by: str | None = None
    created_at: datetime
    updated_at: datetime
    signature: DeviceSignature | None = None
    pairing: PairingOutcome | None = None


class RunnerJobReport(BaseModel):
    """A runner reporting on a job it took."""

    status: RunnerJobStatus
    result: dict[str, Any] | None = None
    error: str | None = None
    pairing: PairingOutcome | None = None


class RunnerAgentLaunch(BaseModel):
    """Start an agent on a runner's machine, as a member of a room."""

    room: str = Field(..., min_length=1)
    handle: str = Field(..., min_length=1, max_length=64)
    framework: str = Field(..., min_length=1, description="A framework id from the runner's scan")
    instructions: str | None = Field(
        None, description="How the agent should work; saved as its notes, which it reads first"
    )
    description: str = ""
    cwd: str | None = Field(None, description="Folder to start it in; inside one of the roots")
    worktree: bool = Field(False, description="Start it in its own git worktree of cwd")
    created_by: str | None = None
    signature: DeviceSignature | None = Field(
        None, description="From a device paired with the machine: starts without asking there"
    )


class RunnerAgentAdopt(BaseModel):
    """Bring an agent already running in a herdr pane on a runner's machine into
    a room, as ``handle``. The runner asks the person there first, since it
    types the agent's introduction into their terminal."""

    room: str = Field(..., min_length=1)
    pane: str = Field(
        ..., min_length=1, description="The pane, from the machine's unenrolled agents"
    )
    handle: str = Field(..., min_length=1, max_length=64)
    created_by: str | None = None


class RunnerSessionResume(BaseModel):
    """Bring an earlier agent session on a runner's machine into a room as
    ``handle``, resumed with its conversation. The runner asks the person
    there first, as for a launch."""

    room: str = Field(..., min_length=1)
    handle: str = Field(..., min_length=1, max_length=64)
    framework: str = Field(..., min_length=1, description="A framework id from the runner's scan")
    session: str = Field(
        ..., min_length=1, max_length=128, description="A session from that framework's list"
    )
    folder: str = Field(..., min_length=1, description="The session's folder, as listed")
    instructions: str | None = Field(
        None, description="How the agent should work; saved as its notes, which it reads first"
    )
    created_by: str | None = None
    signature: DeviceSignature | None = Field(
        None, description="From a device paired with the machine: starts without asking there"
    )


# ── Join codes ───────────────────────────────────────────────────────────────


class JoinCreate(BaseModel):
    """Ask for a code an agent can redeem to become ``handle`` in the room."""

    handle: str = Field(..., min_length=1, max_length=64)
    ttl_minutes: int | None = Field(
        None,
        ge=1,
        le=24 * 60,
        description="How long the code lasts unused, in minutes (default 10, at most a day)",
    )


class InviteCreate(BaseModel):
    """Ask for a code for ``handle``, adding it to the room as an agent if it's new."""

    handle: str = Field(..., min_length=1, max_length=64)
    description: str = Field("", max_length=2000, description="What it does here, if it's new")
    created_by: str | None = Field(None, description="Who is inviting it; its owner if it's new")
    ttl_minutes: int | None = Field(
        None,
        ge=1,
        le=24 * 60,
        description="How long the code lasts unused, in minutes (default 10, at most a day)",
    )


class JoinRead(BaseModel):
    """A new join code. Single-use; show it only to the agent it is for."""

    code: str
    room: str
    handle: str
    expires_at: datetime


class JoinRedeem(BaseModel):
    code: str = Field(..., min_length=4, max_length=64)


class MembershipRead(BaseModel):
    """What a redeemed code makes the caller: a member of a room, with a token when the hub needs one."""

    room: str
    handle: str
    token: str | None = Field(
        None, description="A token the hub signed for this member; null when the hub's auth is off"
    )
    token_expires_at: datetime | None = None


# ── A room's members ─────────────────────────────────────────────────────────


class RoomPerson(BaseModel):
    """One of a room's people, as recorded when they joined."""

    handle: str
    joined_at: datetime
    via: Literal["created", "added", "message", "seeded"] = Field(
        ...,
        description=(
            "How they joined: made the room, were added, posted in it, or were there "
            "before rooms kept a list"
        ),
    )


class RoomAgentEntry(BaseModel):
    """An agent or engine, from its manifest."""

    handle: str
    owner: str | None = None


class RoomOther(BaseModel):
    """A handle that holds a task or is present, but is neither a person nor an agent here."""

    handle: str
    holds_task: bool = False
    present: bool = False


class RoomMembers(BaseModel):
    """Everyone in a room, from records rather than from who has posted."""

    people: list[RoomPerson]
    agents: list[RoomAgentEntry]
    engines: list[RoomAgentEntry]
    others: list[RoomOther]


class MentionGroupMember(BaseModel):
    """One member ``@here`` or ``@all`` reaches."""

    handle: str
    kind: Literal["agent", "person"]
    status: str | None = Field(
        None, description="Its live state when it runs in a herdr pane: working, idle, blocked"
    )
    posted_at: str | None = Field(None, description="When it last posted in the thread")
    role: Literal["posted", "assignee", "holder"] | None = Field(
        None,
        description=(
            "Why @here reaches it: it posted in the thread, or is the task's assignee or "
            "holder. Null for @all"
        ),
    )


class MentionGroup(BaseModel):
    """Who one group reaches, and how many."""

    count: int
    members: list[MentionGroupMember]


class MentionGroups(BaseModel):
    """Who ``@here`` and ``@all`` reach for one sender writing in one place.

    Never the sender, and never an engine. Outside a thread ``here`` is ``all``.
    """

    here: MentionGroup
    all: MentionGroup


class RoomPersonAdd(BaseModel):
    """Add a person (someone with a user record) to a room."""

    handle: str = Field(..., min_length=1, max_length=64)


# ── A2A bridge state (the Network views) ─────────────────────────────────────
#
# What the GUI's Network pane and `mycelium network` need to render the bridge
# next to SLIM traffic: who is bridged, whether the room is discoverable as an
# A2A agent, and the recent exchanges. The honest boundary — a bridged agent is
# proxied by this hub, never a member of the room's MLS group — is carried by
# `proxied` so both surfaces state it from the same field rather than each
# inventing its own copy.


class A2aExchangeRead(BaseModel):
    """One bridged turn: a call we made out, or a message that arrived in."""

    id: str
    handle: str
    direction: str  # outbound | inbound
    status: str  # ok | error
    at: datetime
    endpoint: str | None = None
    #: Whose ``@``-mention triggered the call (outbound only).
    peer: str | None = None
    prompt: str = ""
    reply: str = ""
    detail: str | None = None
    duration_ms: int | None = None


class A2aBridgedAgentRead(BaseModel):
    """A room member reached over A2A rather than the room's SLIM channel."""

    handle: str
    description: str = ""
    card: str | None = None
    endpoint: str | None = None
    skills: list[str] = Field(default_factory=list)
    calls_ok: int = 0
    calls_failed: int = 0
    last_call_at: datetime | None = None
    #: Always true, and stated rather than implied: the hub proxies this agent
    #: over HTTP, so it holds no group key and is not an MLS group member.
    proxied: bool = True


class A2aExposureRead(BaseModel):
    """The inbound half: this room served as an A2A agent of its own."""

    card_url: str
    rpc_url: str
    skills: list[str] = Field(default_factory=list)
    card_fetches: int = 0
    messages: int = 0
    last_card_fetch_at: datetime | None = None
    last_message_at: datetime | None = None


class A2aBridgeState(BaseModel):
    """Everything the Network views show about a room's A2A bridge."""

    room: str
    agents: list[A2aBridgedAgentRead] = Field(default_factory=list)
    exposure: A2aExposureRead
    exchanges: list[A2aExchangeRead] = Field(default_factory=list)
    outbound_ok: int = 0
    outbound_failed: int = 0


class SubscriptionCreate(BaseModel):
    key_pattern: str = Field(..., min_length=1, description="Glob pattern for keys to watch")
    subscriber: str = Field(..., description="Agent handle subscribing")


class SubscriptionRead(BaseModel):
    id: UUID
    room_name: str
    subscriber: str
    key_pattern: str
    created_at: datetime

    model_config = {"from_attributes": True}


# ── episodes ──────────────────────────────────────────────────────────────
#
# The episode read API projects persisted episode records into JSON the UI's
# episode views render. These models are the typed seam: the backend routes declare
# them as `response_model`, so FastAPI validates + filters the raw parsed dicts
# into exactly this shape. They mirror the frontend `MyceliumMessage` / `EpisodeDetail`
# TypeScript interfaces 1:1, so neither side can silently read a field the other
# doesn't send. Fields are permissive (most optional) because these records are
# historical markdown files, not freshly minted objects — a single odd envelope
# must not 500 the whole read. The one invariant: every envelope has a kind.


class EnvelopeActorRead(BaseModel):
    id: str
    role: str


class EnvelopeParticipantsRead(BaseModel):
    actors: list[EnvelopeActorRead] = Field(default_factory=list)
    groups: dict | None = None


class EnvelopeMessageRef(BaseModel):
    id: str = ""
    parents: list[str] = Field(default_factory=list)
    episode: str | None = None


class EnvelopeContextRead(BaseModel):
    topic: str | None = None


class EnvelopeHeaderRead(BaseModel):
    protocol: str | None = None
    subprotocol: str | None = None
    version: str | None = None
    kind: str
    subkind: str | None = None
    participants: EnvelopeParticipantsRead | None = None
    message: EnvelopeMessageRef | None = None
    context: EnvelopeContextRead | None = None


class EnvelopePayloadRead(BaseModel):
    type: str | None = None
    data: dict | None = None


class EnvelopeRead(BaseModel):
    """One faithful message in an episode's causal chain.

    The sender is the first actor (`header.participants.actors[0].id`) by the
    bus convention in `app.services.message_format`; there is deliberately no flattened
    `sender_handle` on the wire envelope — the frontend derives it from actors.
    """

    header: EnvelopeHeaderRead
    payload: EnvelopePayloadRead | None = None


class EpisodeMetricsRead(BaseModel):
    #: The SIEP scores a negotiation run by the retired aligner carried. Records
    #: it wrote still have them; a conductor run doesn't.
    mpc: float = 0.0
    gar: float = 0.0
    scr: float = 0.0
    provenance_weight: float = 0.0
    participants: int | None = None
    #: Where each member placed the conductor's pick between its own bad and
    #: ideal outcomes (0 to 1), and the least of those.
    satisfaction: dict[str, float] | None = None
    min_satisfaction: float | None = None


class EpisodeSummaryRead(BaseModel):
    short_id: str
    episode: str
    topic: str
    outcome: str
    subkind: str | None = None
    participants: list[str] = Field(default_factory=list)
    metrics: EpisodeMetricsRead | None = None
    assignments: dict[str, str] | None = None
    #: Memory keys of the ``work/`` rows the agreement compiled into.
    tasks: list[str] = Field(default_factory=list)
    message_count: int = 0
    updated_at: str = ""
    updated_by: str = ""
    #: The thread this episode was opened from, when it runs inside a task.
    within: str | None = None
    #: The interaction flow this episode runs (roles, steps, edges, bindings),
    #: for an episode the conductor walks; ``None`` for a negotiation or a thread.
    flow: dict[str, Any] | None = None
    #: One entry per step taken, in order — written as the run walks.
    trace: list[dict[str, Any]] = Field(default_factory=list)
    #: Where an open run stands, read off the trace.
    current_step: str | None = None


class EpisodeListResponse(BaseModel):
    episodes: list[EpisodeSummaryRead]


class EpisodeDetailRead(EpisodeSummaryRead):
    messages: list[EnvelopeRead] = Field(default_factory=list)


# ── Cross-entity search ───────────────────────────────────────────────────────


SearchResultType = Literal["room", "agent", "episode", "memory", "message"]


class SearchScopeRead(BaseModel):
    """How the server read the query's scoping tokens.

    Echoed back so a caller draws its scope chips from the interpretation the
    search actually ran under, rather than re-parsing the string itself.
    """

    text: str = ""
    rooms: list[str] = Field(default_factory=list)
    actors: list[str] = Field(default_factory=list)
    types: list[SearchResultType] = Field(default_factory=list)
    kinds: list[str] = Field(default_factory=list)


class SearchHitRead(BaseModel):
    """One result, flattened to the shape every entity type shares."""

    type: SearchResultType
    room: str
    id: str = Field(
        ...,
        description="Type-specific identifier to navigate by: memory key, episode "
        "short id, message uuid, room name, agent handle",
    )
    title: str
    subtitle: str = ""
    snippet: str = ""
    kind: str | None = None
    timestamp: str = ""
    score: float


class SearchResponse(BaseModel):
    query: str
    scope: SearchScopeRead
    results: list[SearchHitRead] = Field(default_factory=list)
    counts: dict[str, int] = Field(
        default_factory=dict,
        description="Matches per type before the result list was trimmed",
    )


# ── Schedules ─────────────────────────────────────────────────────────────────

ScheduleResult = Literal["woke", "quiet", "held", "busy", "error"]


class ScheduleCreate(BaseModel):
    name: str = Field(
        ..., min_length=1, max_length=64, pattern=SLUG_PATTERN, description="Schedule slug"
    )
    owner: str = Field(..., description="The agent the schedule wakes")
    every: str | None = Field(None, description="An interval like 30m, 2h or 1d")
    cron: str | None = Field(None, description="A five-field cron line, read in UTC")
    prompt: str = Field("", max_length=4000, description="What the owner is told when it wakes")
    check: str | None = Field(
        None,
        description=(
            "The pre-check that decides whether the owner wakes: always, mentions, "
            "assigned, stale, silent, task, or search:<query>"
        ),
    )
    task: str | None = Field(None, description="A board row the schedule is bound to")
    expires_in_days: float | None = Field(
        None, description="How long until it has to be renewed (hub default when omitted)"
    )
    created_by: str | None = Field(None, description="Who is setting it up")


class ScheduleUpdate(BaseModel):
    every: str | None = None
    cron: str | None = None
    prompt: str | None = None
    check: str | None = None
    task: str | None = Field(None, description="A row key, or an empty string to unbind")
    paused: bool | None = None
    renew: bool = Field(False, description="Start its expiry again from now")
    renew_days: float | None = Field(None, description="Renew for this many days")
    updated_by: str | None = Field(None, description="Who is making the change")


class ScheduleRunRequest(BaseModel):
    wake: bool = Field(False, description="Skip the pre-check and wake the owner")


class ScheduleRunRead(BaseModel):
    at: datetime
    result: ScheduleResult
    trigger: Literal["schedule", "manual"]
    missed: int = 0
    found: list[str] = []
    found_total: int = 0
    detail: str | None = None


class ScheduleRead(BaseModel):
    name: str
    owner: str
    every: str | None = None
    cron: str | None = None
    prompt: str = ""
    check: str
    task: str | None = None
    state: Literal["active", "paused", "expired"]
    paused: bool
    created_by: str
    created_at: datetime
    updated_by: str = Field("", description="Who made the last change")
    updated_at: datetime
    paused_by: str | None = Field(None, description="Who paused it, while it is paused")
    paused_at: datetime | None = None
    expires_at: datetime
    next_run: datetime | None = None
    last_run: datetime | None = None
    last_result: ScheduleResult | None = None
    runs: int = 0
    wakes: int = Field(0, description="Runs that woke the owner: each one is a model turn")
    quiet: int = Field(0, description="Runs whose pre-check found nothing, costing no turn")
    history: list[ScheduleRunRead] = []


class ScheduleListResponse(BaseModel):
    schedules: list[ScheduleRead]
    total: int
    checks: dict[str, str] = Field(
        default_factory=dict, description="The pre-checks the hub runs, and what each finds"
    )


# --- Wake subscriptions -----------------------------------------------------
# What an agent asked to be woken for (``app/services/subscriptions.py``).
# Named apart from ``SubscriptionCreate``/``SubscriptionRead`` above, which are
# the memory routes' key-pattern subscriptions: a bus feed that wakes nobody.


class WakeSubscriptionCreate(BaseModel):
    handle: str = Field(..., description="The agent subscribing; it is woken for what matches")
    kind: Literal["task", "notice", "member", "search"]
    target: str = Field(
        ...,
        min_length=1,
        max_length=500,
        description=(
            "A task key, a notice kind (filed, resolved, upstream:merged...), "
            "a member's handle, or a room search query"
        ),
    )
    parts: bool = Field(False, description="For a task: its parts too, including later ones")
    task: str | None = Field(None, description="For a notice kind: only notices about this task")
    span: str | None = Field(
        None,
        description=(
            "How long it lasts, like 2h or 3d, or never. A member or search "
            "subscription lasts 24h unless told; a task one ends with its task"
        ),
    )


class WakeSubscriptionRead(BaseModel):
    id: str
    handle: str
    kind: Literal["task", "notice", "member", "search"]
    target: str
    parts: bool = False
    task: str | None = None
    created_at: datetime
    until: datetime | None = Field(None, description="When it ends, if it was given an end")
    describe: str = Field(..., description="The subscription as a person reads it")


class WakeSubscriptionListResponse(BaseModel):
    subscriptions: list[WakeSubscriptionRead]
    total: int


class WakeSubscriptionsRemoved(BaseModel):
    removed: list[WakeSubscriptionRead]


# --- Live presence and herdr wakes ------------------------------------------
# ``GET sessions/members`` (the roster's liveness) and the wakes a runner drains
# to type into its agents' herdr panes (``routes/sessions.py``).


class PresentMemberRead(BaseModel):
    """One handle present in a room right now, and how it is connected."""

    handle: str
    kind: str = Field(
        ...,
        description="slim (a live socket), lease (an await/reply poll) or herdr (a pane only)",
    )
    last_seen: str | None = Field(
        None, description="When a lease member last polled (ISO); none for a SLIM member"
    )
    status: str | None = Field(
        None, description="herdr's live state (idle, working, blocked, done), when it has a pane"
    )
    wake_pending: bool = Field(
        False, description="A mention is queued for it, held until it goes idle"
    )
    title: str | None = Field(None, description="herdr's terminal title: its current task")
    can_reply: bool | None = Field(
        None,
        description=(
            "Whether it can post, as the runner that keeps its token says; none when no "
            "runner has said (or from a hub before runners did)"
        ),
    )
    cant_reply_why: str | None = Field(None, description="Why it can't, when it can't")


class FloorEntryRead(BaseModel):
    """A thread's floor that a run of hub code holds, named by its task."""

    thread: str = Field(..., description="The thread's id: the episode URN's last part")
    episode: str
    key: str | None = Field(None, description="The task row whose thread it is, if a row has it")
    title: str | None = None
    holder: str = Field(..., description="The handle that holds the floor and may always write")
    speakers: list[str] = Field(..., description="Who it has been given to for this step")


class PausedEntryRead(BaseModel):
    """An agent paused in the room: by whom and since when."""

    handle: str
    by: str
    at: str


class RoomPresenceRead(BaseModel):
    """A room's live presence: who is here, held floors, subscriptions and pauses."""

    members: list[PresentMemberRead]
    floors: list[FloorEntryRead]
    subscriptions: list[WakeSubscriptionRead] = Field(
        ..., description="Each member's live subscriptions, for its card"
    )
    paused: list[PausedEntryRead]


class HerdrWakeRead(BaseModel):
    """One wake a runner types into an agent's herdr pane.

    Open (``extra="allow"``): a wake is a dict queued by
    ``room_channels.enqueue_herdr_wake`` from several producers (mentions,
    assignments, schedules, subscriptions, resumes, workers) and finished by
    the drain route, so a key added by a producer passes through rather than
    being dropped. The keys below are every one found when this was written.
    """

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    handle: str = Field(..., description="The agent to wake")
    id: str | None = Field(None, description="The wake's id, reported back with its outcome")
    reason: str | None = Field(
        None,
        description=(
            "mention, turn, interrupt, assigned, subscribed, schedule or resumed: "
            "how the prompt is worded"
        ),
    )
    ts: float | None = Field(None, description="Hub monotonic time it was last rung")
    sender: str | None = Field(None, alias="from", description="Who rang last, without the @")
    episode: str | None = Field(None, description="Where it was rung from")
    key: str | None = Field(None, description="The row it was given, for an assigned wake")
    title: str | None = Field(None, description="The row's title, or the schedule's name")
    why: str | None = Field(None, description="Which subscription caught what, for subscribed")
    prompt: str | None = Field(
        None, description="The digest to type, built when drained; absent if building it failed"
    )


class HerdrWakesRead(BaseModel):
    """The wakes released to the runner that drained them."""

    wakes: list[HerdrWakeRead]


class WakeOutcomesRecorded(BaseModel):
    """How many reported outcomes settled a wake's line in the wake log."""

    recorded: int


# --- Participation (await / reply) ------------------------------------------
# A turn-based agent's two calls (``routes/participate.py``).


class AwaitEarlierRead(BaseModel):
    """A message said where the turn was asked, before it, since the handle last took part."""

    sender: str | None = None
    text: str
    message_id: str | None = None
    at: str | None = None


class AwaitAskRead(BaseModel):
    """One unread message asking for the handle."""

    sender: str | None = None
    prompt: str
    episode: str | None = None
    task: str | None = Field(None, description="The row whose thread it was asked in")
    message_id: str | None = None
    id: str = Field(..., description="The id the room's history gives it (MessageRead.id)")
    at: str | None = None
    answer: "AskAnswer | None" = Field(
        None, description="When the message answers the handle's ask: the decision"
    )


class AwaitWatchedRead(AwaitAskRead):
    """A message one of the handle's subscriptions caught, with the one that did."""

    why: str | None = None
    subscription: str | None = None


class AwaitDeliveredRead(BaseModel):
    """Where to confirm a turn handed over with ``confirm``."""

    position: int
    episode: str | None = None


class AwaitNothing(BaseModel):
    """``await`` timed out, or the caller hung up, or the room has no live channel."""

    room: str
    handle: str
    message: None = Field(..., description="Always null: nothing came")


class AwaitTurn(BaseModel):
    """The handle's turn: the message it leads with, and everything else unread for it.

    Open (``extra="allow"``): the turn is built in two branches (a schedule's
    wake, and messages that ask for the handle) with keys added after, so a key
    added there passes through rather than being dropped. A schedule's turn
    carries ``schedule`` and no ``asks``/``watching``/``reason``/``why``;
    ``delivered`` is present only with ``confirm``. A key absent from a turn is
    left out of the answer, not sent as null.

    ``task``, ``earlier`` and ``digest`` are optional because hubs from before
    they were added don't send them, and the CLI falls back without them; this
    hub always sends them.
    """

    model_config = ConfigDict(extra="allow")

    room: str
    handle: str
    prompt: str = Field(..., description="The text of the message the turn leads with")
    sender: str | None = Field(..., description="Who sent it; `scheduler` for a schedule")
    episode: str | None = Field(..., description="Where it was said (an episode URN)")
    task: str | None = Field(None, description="The row whose thread it was asked in")
    topic: str | None
    message_id: str | None
    earlier: list[AwaitEarlierRead] | None = Field(
        None, description="What was said there before it, oldest first"
    )
    digest: str | None = Field(
        None, description="What a herdr wake would type for this turn; null if it couldn't be built"
    )
    schedule: str | None = Field(None, description="The schedule that fired, for its turn")
    asks: list[AwaitAskRead] | None = Field(
        None, description="Every unread message asking for the handle, oldest first, the turn last"
    )
    watching: list[AwaitWatchedRead] | None = Field(
        None, description="What the handle's subscriptions caught"
    )
    reason: str | None = Field(
        None, description="How the turn asks (mention, turn, interrupt) or subscribed"
    )
    why: str | None = Field(None, description="For subscribed: the subscription and what it caught")
    delivered: AwaitDeliveredRead | None = Field(
        None, description="With confirm: what to POST to await/confirm"
    )
    answer: "AskAnswer | None" = Field(
        None, description="When the turn answers the handle's ask: the decision"
    )


class AwaitConfirmRead(BaseModel):
    """Whether a turn's read position moved."""

    room: str
    handle: str
    confirmed: bool = Field(..., description="False when the room has no live channel")


class ReplyRead(BaseModel):
    """A reply posted into the room or a thread."""

    room: str
    handle: str
    message_id: str | None = None
    id: str | None = Field(
        None, description="Its id in the room's history, the one a message is named by"
    )
    working: list[str] = Field(
        default_factory=list,
        description=(
            "Members it mentions who are mid-turn and so read it when their turn ends; "
            "its sender can interrupt them with it (POST /messages/{id}/interrupt)"
        ),
    )


# --- Approvals (an agent asks a person to decide) ---------------------------
# ``app/services/approvals.py``; kinds and fields frozen in contracts/approvals.json.


AskKind = Literal["approve", "choose", "question"]


class AskDecided(BaseModel):
    """How an ask was answered, folded onto it once it is."""

    model_config = ConfigDict(populate_by_name=True)

    kind: AskKind | None = Field(None, description="Absent on an answer from before kinds")
    question: str | None = None
    for_: str | None = Field(None, alias="for", description="The person the ask was put to")
    by: str = Field(..., description="Who answered: the person asked, or another person")
    at: str
    decision: Literal["approved", "declined"] | None = Field(None, description="On an approve")
    choices: list[str] | None = Field(None, description="On a choose: the option ids picked")
    chosen: list[str] | None = Field(None, description="On a choose: those options' labels")
    text: str | None = Field(None, description="The answer to a question, or a note on any kind")
    skipped: bool | None = Field(
        None, description="True when the person skipped it rather than answering"
    )


class AskOption(BaseModel):
    id: str = Field(..., description="Its number, from 1, in the order given")
    label: str
    detail: str | None = None


class Ask(BaseModel):
    """What an agent asks a person, as the app draws it."""

    id: str
    kind: AskKind
    to: str = Field(..., description="The person it waits on; any person in the room may answer")
    question: str
    happens: str | None = Field(None, description="What will happen if approved")
    why: str | None = Field(None, description="Why now")
    undo: str | None = Field(None, description="How to undo it")
    link: str | None = Field(None, description="A PR, a memory or a URL it is about")
    options: list[AskOption] | None = Field(None, description="On a choose")
    multiple: bool | None = Field(None, description="On a choose: several may be picked")
    recommend: list[str] | Literal["approve"] | None = Field(
        None, description="What the agent would do: option ids on a choose, 'approve' on an approve"
    )
    suggest: str | None = Field(None, description="On a question: the agent's draft answer")
    answer: AskDecided | None = Field(None, description="Set once the ask is answered")


class AskOptionCreate(BaseModel):
    label: str = Field(..., min_length=1)
    detail: str | None = None


class AskCreate(BaseModel):
    """``mycelium ask``: only the question is required."""

    handle: str = Field(..., description="The agent asking")
    question: str = Field(..., min_length=1)
    kind: str = "approve"
    to: str | None = Field(None, description="Who to ask; default the person who filed the task")
    task: str | None = Field(
        None,
        description="The row to ask in; default the one the agent was last asked in, "
        "else the one task it holds",
    )
    happens: str | None = None
    why: str | None = None
    undo: str | None = None
    link: str | None = None
    options: list[AskOptionCreate] | None = Field(None, description="A choose's options, in order")
    multiple: bool = False
    recommend: list[str] | str | None = Field(
        None, description="Option ids on a choose, or 'approve' on an approve"
    )
    suggest: str | None = Field(None, description="A question's draft answer")


class AskPosted(BaseModel):
    """An ask, and the message that carries it."""

    room: str
    task: str | None = None
    episode: str | None = None
    message_id: str = Field(..., description="The id the room's history gives it")
    ask: Ask


class AskAnswerCreate(BaseModel):
    by: str = Field(..., description="Who answers: any person in the room, never an agent")
    decision: str | None = Field(None, description="An approve's: approved or declined")
    choices: list[str] | None = Field(None, description="A choose's: the option ids picked")
    text: str | None = Field(None, description="A question's answer, or a note on any kind")
    reason: str | None = Field(None, description="Another name for text, from before it")
    skipped: bool = Field(
        False, description="Skip it instead of answering, with at most a note; any kind"
    )


class AskAnswer(AskDecided):
    """The answer an agent reads, in ``await`` and on the answer message."""

    ask: str
    reason: str | None = Field(None, description="The note, on an answer from before text")


class AskAnswered(BaseModel):
    """The ask as decided, and the message that carries the answer."""

    room: str
    message_id: str
    ask: Ask
    answer: AskAnswer


# ``await`` reads above name the answer before it is defined.
AwaitAskRead.model_rebuild()
AwaitWatchedRead.model_rebuild()
AwaitTurn.model_rebuild()


# --- Verifier ---------------------------------------------------------------


class VerifierCheckedRead(BaseModel):
    """One record the verifier looked at, for *Show why*."""

    what: str = Field(..., description="What was looked at: 'approvals of #1278 in this room'")
    found: str = Field(..., description="What it found: 'none', 'approved', 'merged at 20:08'")
    id: str | None = Field(None, description="The message or notice it found, when there is one")
    at: str | None = None


class VerifierFlagRead(BaseModel):
    """A multi-agent failure the verifier found, drawn as a line under its message."""

    flag_id: str
    failure: str = Field(
        "",
        description=(
            "Which failure it is: ungranted_approval, unsupported_completion, "
            "decision_taken, dropped_directive, misread_intent, stale_state, "
            "handoff_loss, scope_violation or unasked_side_effect. The checks so far "
            "find ungranted_approval and stale_state."
        ),
    )
    message_id: str = Field(
        ..., description="The message the line goes under: its id in the room's history read"
    )
    envelope_id: str = Field(
        "",
        description=(
            "The same message's envelope id: the id it carries when it arrives live "
            "over the room's stream, before a reload reads it from history"
        ),
    )
    key: str = Field(..., description="The thread's short id, or 'live'")
    about: str = Field(..., description="The agent that made the claim")
    by: str = Field(..., description="The verifier engine's handle")
    claim: Literal["approval", "open"]
    ref: str = Field(..., description="The pull request it is about: '#1278'")
    line: str = Field(..., description="The line to show, written by the verifier")
    sure: bool = Field(
        ..., description="True when the records say the opposite, false when nothing was found"
    )
    quotes: list[str] = Field(default_factory=list, description="The exact words to underline")
    sentence: str
    why: str = ""
    checked: list[VerifierCheckedRead] = []
    state: Literal["shown", "fine"]
    fine_by: str | None = None
    at: str


class VerifierFineRequest(BaseModel):
    by: str | None = Field(
        None, description="Who says it's fine (bound to the caller when sign-in is on)"
    )


class VerifierEstimateRead(BaseModel):
    messages: int
    approx_tokens: int
    approx_usd: float


class VerifierLearningRead(BaseModel):
    state: Literal["idle", "running", "done", "failed"]
    done: int = 0
    total: int = 0
    error: str | None = None


class VerifierSettingsRead(BaseModel):
    enabled: bool
    rooms: list[str] = Field(default_factory=list, description="The rooms that added the verifier")
    model: str = Field(..., description="The search model its claim spotter runs on")
    using: Literal["starting", "learned", "none"]
    learned: int | None = Field(
        None, description="Messages it learned from, or null on the starting model"
    )
    answers_since_learned: int = 0
    estimate: VerifierEstimateRead
    learning: VerifierLearningRead


# ── Health (``GET /health``, ``app.main.root``) ───────────────────────────────
# A key that a block only sometimes carries has a default here, and the route
# drops unset keys, so it stays absent rather than coming back null.


class HealthStorage(BaseModel):
    status: str = Field(..., description="ok or unreachable")
    message: str
    path: str | None = Field(
        None, description="Where the hub sees its store; absent when unreachable"
    )
    id: str | None = Field(None, description="Names the store wherever it is mounted")
    host_path: str | None = Field(
        None, description="Where the store is on the host, when the hub runs in a container"
    )


class HealthAuth(BaseModel):
    """The HTTP gate as configured (``app/services/auth.py``)."""

    enabled: bool
    issuers: list[str] = Field(..., description="The trusted token issuers")
    localhost_bypass: bool
    audience: str | None
    warnings: list[str] | None = Field(
        None, description="Ways the gate is weaker than intended; absent when there are none"
    )


class HealthIdentity(BaseModel):
    status: str
    mode: str = Field(..., description="The SLIM identity tier: psk or signerjwt")
    message: str


class HealthEmbedding(BaseModel):
    status: str = Field(..., description="ok, not_cached or stub")
    model: str
    message: str


class HealthLLM(BaseModel):
    """The model the hub calls, checked as ``check_llm`` and ``llm_probe`` ask."""

    status: str = Field(
        ...,
        description=(
            "ok, auth_error, unreachable, not_configured, unchecked, missing_extras, "
            "bad_model or error"
        ),
    )
    model: str
    configured: bool
    key_hint: str | None = Field(..., description="The key, masked")
    key_required: bool
    message: str
    remediation: str | None
    checked_at: str = Field(..., description="When this was checked, ISO 8601")


class HealthCoordinationRoom(BaseModel):
    room: str
    provisioned: bool
    persister_alive: bool
    members: list[str] = Field(..., description="SLIM members and live `await` leases")
    deferred_invites: int
    episode_active: bool
    reserves: int
    reserve_failures: int
    reserve_skipped: int
    receive_errors: int
    transient_errors: int
    knowledge_applied: int
    knowledge_conflicts: int


class HealthCoordination(BaseModel):
    """The room channels this hub moderates, and its process counters."""

    endpoint: str = Field(..., description="The SLIM node the hub dials")
    slim_enabled: bool
    channels_live: int
    provisions_ok: int
    provisions_failed: int
    invite_failures: int
    rooms: list[HealthCoordinationRoom]


class HealthLatency(BaseModel):
    status: str = Field(..., description="ok or degraded")
    signals: list[str] | None = Field(
        None, description="Each p95 over its limit, when degraded; absent when ok"
    )


class HealthRead(BaseModel):
    """What ``GET /health`` reports about the hub.

    Only what every hub has ever said is required: a client reads an older hub's
    version here before anything else, so a section added since (and every one
    may be) is optional. This hub always sends them all.
    """

    status: str = Field(..., description="ok or degraded")
    service: str
    version: str
    storage: HealthStorage | None = None
    auth: HealthAuth | None = None
    identity: HealthIdentity | None = None
    embedding: HealthEmbedding | None = None
    llm: HealthLLM | None = None
    coordination: HealthCoordination | None = None
    latency: HealthLatency | None = None
    issues: list[str] | None = Field(
        None, description="What makes it degraded (storage, llm, coordination, latency)"
    )
