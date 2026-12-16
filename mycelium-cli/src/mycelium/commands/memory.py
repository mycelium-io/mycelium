# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Memory commands: persistent namespaced memory operations.

Reads and writes resolve against the hub over HTTP; the hub owns the one store
(markdown files + the JSONL search index). A spoke needs no local replica.
"""

import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import typer
from rich.markup import escape
from rich.table import Table

from mycelium import identity, rooms, terminal
from mycelium import memory as room_memory
from mycelium.cli_options import acts_as, confirms, emits_json, in_room, paged, room_or_exit
from mycelium.client import hub_error_detail, typed_client
from mycelium.config import MyceliumConfig
from mycelium.doc_ref import doc_ref
from mycelium.filesystem import (
    get_room_dir,
    serialize_memory,
    write_hub_memories,
)
from mycelium.render import blocks as render_blocks
from mycelium.render import run as render_run
from mycelium.terminal import Console
from mycelium.text_input import takes_text
from mycelium_backend_client.errors import UnexpectedStatus
from mycelium_backend_client.models import (
    ExpandedMemoryRead,
    LinkIntegrityRead,
    LinkRead,
    MemoryLinksRead,
    MemoryRead,
    RoomReindexRead,
    TransclusionRead,
)

app = typer.Typer(
    help="Read and write persistent memories scoped to rooms. Memories are markdown files in .mycelium/rooms/. Supports semantic vector search via a local JSONL index.",
    no_args_is_help=True,
)
console = Console()


def _get_client():
    """The shared authenticated OpenAPI client (see ``mycelium.client``)."""
    return typed_client()


def _hub_url() -> str:
    """The hub API URL this client resolves memory against."""
    return MyceliumConfig.load().server.api_url


@contextmanager
def _hub_session() -> Iterator[Any]:
    """Yield a hub client, reporting an unreachable hub instead of raising.

    Memory lives on the hub, so a hub that is down or misconfigured is an
    ordinary outcome to state plainly rather than a traceback.
    """
    with _get_client() as client:
        try:
            yield client
        except httpx.HTTPError as exc:
            console.print(f"[red]Error:[/red] can't reach the hub at {_hub_url()}: {exc}")
            console.print(
                "[dim]Check the hub is running ('mycelium status'), or point "
                "server.api_url at it.[/dim]"
            )
            raise typer.Exit(1) from exc
        except UnexpectedStatus as exc:
            detail = hub_error_detail(exc.content)
            suffix = f": {detail}" if detail else "."
            console.print(
                f"[red]Error:[/red] hub at {_hub_url()} returned HTTP {exc.status_code}{suffix}"
            )
            raise typer.Exit(1) from exc


def _unset_to_none(field: Any) -> Any:
    """Normalize a generated-client UNSET field to None."""
    from mycelium_backend_client.types import UNSET

    return None if isinstance(field, type(UNSET)) else field


def _meta_dict(field: Any) -> dict[str, Any]:
    """A memory's unmanaged frontmatter as a plain dict (empty when it has none)."""
    field = _unset_to_none(field)
    if hasattr(field, "to_dict"):
        field = field.to_dict()
    return field if isinstance(field, dict) else {}


def _value_text(value: Any) -> str:
    """Flatten a memory value to display text.

    A value is either a plain string or a structured dict (category keys carry
    ``text``/``logged_at``/``category``; a JSON memory carries its own shape).
    Structured values with no ``text`` render as pretty JSON.
    """
    if hasattr(value, "to_dict"):
        value = value.to_dict()
    if isinstance(value, dict):
        text = value.get("text")
        return text if text is not None else json.dumps(value, indent=2, default=str)
    return "" if value is None else str(value)


def _parse_meta_pairs(pairs: list[str] | None) -> dict[str, Any]:
    """Parse repeated ``--meta key=value`` into frontmatter.

    Values are read as JSON when they parse (so ``true``, ``3``, and
    ``[a, b]`` land as their real types) and as plain strings otherwise, which
    is what a key like ``supersedes=decisions/db-v1`` wants.
    """
    frontmatter: dict[str, Any] = {}
    for pair in pairs or []:
        if "=" not in pair:
            console.print(f"[red]Error:[/red] --meta expects key=value, got '{pair}'.")
            raise typer.Exit(1)
        name, _, raw = pair.partition("=")
        try:
            frontmatter[name.strip()] = json.loads(raw)
        except json.JSONDecodeError:
            frontmatter[name.strip()] = raw
    return frontmatter


def _get_active_room(room: str | None) -> str:
    """The room to use, in ``caller.room``'s order."""
    return room_or_exit(MyceliumConfig.load(), room)


def _echo_json(data: Any) -> None:
    """Print ``data`` as JSON and nothing else, for ``--json``."""
    terminal.echo(json.dumps(data, indent=2, default=str))


@doc_ref(
    usage="mycelium memory set <key> [<value>] [--body <markdown>] [--file <path>] [--handle <handle>]",
    desc="Write a memory (upsert). The value comes from the positional argument, <code>--body</code>, or <code>--file</code> (<code>-</code> reads stdin): exactly one of them. A key is stored as typed; a key under a board namespace (<code>work/</code>, <code>decisions/</code>, <code>status/</code>, <code>failed/</code>) takes one name. Always upserts; the backend handles versioning.",
    group="memory",
)
@app.command(name="set")
@takes_text("value", "The memory: markdown, plain text or JSON.", noun="value")
@in_room("room")
@acts_as("handle")
def memory_set(
    key: str = typer.Argument(..., help="Memory key (e.g. 'status/deploy', 'project/config')"),
    value: str = typer.Argument(..., help="Memory value (string or JSON)"),
    room: str | None = None,
    handle: str | None = None,
    no_embed: bool = typer.Option(False, "--no-embed", help="Skip vector embedding"),
    tags: str | None = typer.Option(None, "--tags", "-t", help="Comma-separated tags"),
    expandable: bool = typer.Option(
        False, "--expandable", help="Let other memories pull this one inline with ![[key]]"
    ),
    meta: list[str] | None = typer.Option(
        None,
        "--meta",
        "-m",
        help="Extra frontmatter as key=value (repeatable), e.g. -m supersedes=decisions/db-v1",
    ),
    kind: str | None = typer.Option(
        None,
        "--kind",
        "-k",
        help="What you learned: fact, finding or dead-end. It shows in the room's memory graph.",
    ),
    task: str | None = typer.Option(
        None,
        "--task",
        help="The task it was learned in (default: the task of what it came from)",
    ),
    derived_from: str | None = typer.Option(
        None,
        "--derived-from",
        help="Comma-separated keys of the memories it came from",
    ),
    still_open: bool = typer.Option(
        False, "--open", help="Still being worked on; settle it with `mycelium memory settle`"
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Run the memory's mycelium-render blocks and show each one's size; save nothing",
    ),
    rerun: bool = typer.Option(
        False,
        "--rerun",
        help="Run every mycelium-render block again, including ones whose text didn't change",
    ),
) -> None:
    """Write a memory to a room's persistent namespace (upsert).

    The value comes from the positional argument, --body, or --file; exactly
    one of them.

    A key is stored as typed, and the hub decides what it accepts, the same
    as for a write from the app. Every key under work/, decisions/, status/ and
    failed/ is a row on the board, so one there takes one name, without
    folders. Under work/, decisions/, context/, status/ and procedures/ the
    value is recorded with when it was written.

    Always upserts; the backend handles versioning.

    A mycelium-render block in the value runs once, here, in this checkout,
    and what it made is saved beside the text with the facts of the run
    (branch, HEAD, uncommitted changes, exit code, time, handle). A block
    whose text is unchanged from the memory's last version keeps what it
    made then and runs nothing, so editing someone's review never runs their
    commands; --rerun runs every block again. The save prints what each block
    made, to check your prose against. --dry-run runs the blocks and shows
    each one's size without saving; a block over the size limit stops the
    save and says which.

    Examples:
        mycelium memory set status/deploy ACTIVE
        mycelium memory set decisions/db-choice "Chose AgensGraph for graph+SQL+vector"
        mycelium memory set work/api-server "Built 12 endpoints with auth"
        mycelium memory set reference/spec --file spec.md
        cat notes.md | mycelium memory set context/notes -f -
        mycelium memory set glossary/thread "A thread is a task's conversation." --expandable
        mycelium memory set decisions/db "Postgres" -m supersedes=decisions/db-v1
        mycelium memory set audit/nightly-ignores-lockfile "The nightly build ignores the lockfile" \\
            --kind finding --derived-from audit/tuesday-ci-log --task work/pin-strcase-utils
    """
    try:
        room_memory.check_key(key)
    except ValueError as e:
        console.print(f"[red]Error:[/red] {escape(str(e))}")
        raise typer.Exit(1) from e

    room_name = _get_active_room(room)
    handle = identity.resolve_actor(MyceliumConfig.load(), override=handle)

    # Extra frontmatter rides as an additional property; the generated client
    # passes unknown fields through, so no client regen is needed.
    frontmatter = _parse_meta_pairs(meta)
    if expandable:
        frontmatter["expandable"] = True
    # What the team learned (the hub checks these, and refuses a bad one).
    derived = [k.strip() for k in derived_from.split(",") if k.strip()] if derived_from else None
    frontmatter |= room_memory.learned(kind, task, derived, still_open=still_open)

    blocks, rendered = _render_blocks(value, handle, room_name, key, rerun=rerun)
    if dry_run:
        _say_sizes(blocks, rendered)
    _check_limits(rendered)
    if dry_run:
        terminal.echo("Nothing saved (--dry-run).")
        return
    if rendered:
        frontmatter[render_blocks.FROZEN_KEY] = [r.entry for r in rendered]

    item = room_memory.memory_item(
        key,
        # The newline a file ends with isn't part of the memory: the hub drops
        # it from the body, so leaving it in the value would make each
        # `get --body` → `set --file` round trip one line longer.
        value.rstrip("\n"),
        handle=handle,
        embed=not no_embed,
        tags=[t.strip() for t in tags.split(",")] if tags else None,
        meta=frontmatter,
    )

    # Write to hub (single store; spoke has no local copy)
    with _hub_session() as client:
        try:
            saved = room_memory.save_memory(client, room_name, item)
        except UnexpectedStatus as e:
            # A validation refusal, or nothing saved, is said here; any other
            # refusal is the session's to report.
            if e.status_code != 422 and e.status_code >= 400:  # noqa: PLR2004
                raise
            said = hub_error_detail(e.content) or "it gave no reason"
            console.print(f"[red]Error:[/red] the hub didn't save {room_name}/{key}: {said}")
            raise typer.Exit(1) from e
        console.print(f"[green]Memory set:[/green] {room_name}/{key} (v{saved.version})")
    if blocks:
        # What was frozen, as text, so the agent checks its prose against it.
        terminal.echo(render_run.digest(blocks, rendered))
    if kind:
        _say_learned(room_name, key)


def _render_blocks(
    value: str, handle: str, room_name: str, key: str, *, rerun: bool
) -> tuple[list[Any], list[Any]]:
    """The value's structured blocks, and its render blocks frozen: kept from
    the memory's last version where unchanged, else run once here. A block
    the save can't use stops it before anything runs."""
    try:
        blocks = render_run.check_blocks(value)
    except render_blocks.BlockError as e:
        console.print(f"[red]Error:[/red] {escape(str(e))}")
        raise typer.Exit(1) from e
    if not any(not b.interactive for b in blocks):
        return blocks, []
    kept = {} if rerun else _stored_entries(room_name, key)
    return blocks, render_run.render(blocks, Path.cwd(), handle, kept=kept)


def _stored_entries(room_name: str, key: str) -> dict[str, dict[str, Any]]:
    """What the memory's last version froze, by source; nothing for a new memory."""
    with _hub_session() as client:
        try:
            stored = room_memory.read_memory(client, room_name, key)
        except UnexpectedStatus as e:
            if e.status_code == 404:  # noqa: PLR2004
                return {}
            raise
    return render_run.kept_entries(_meta_dict(stored.meta).get(render_blocks.FROZEN_KEY))


def _check_limits(rendered: list[Any]) -> None:
    """Stop the save when what the blocks froze is over the limit, naming the block."""
    try:
        render_run.check_limits(rendered)
    except render_blocks.BlockError as e:
        console.print(f"[red]Error:[/red] {escape(str(e))}")
        raise typer.Exit(1) from e


def _say_sizes(blocks: list[Any], rendered: list[Any]) -> None:
    """``--dry-run``: each render block's size, before the limit is checked."""
    if not rendered:
        found = f"{len(blocks)} block(s) to act on, none to run" if blocks else "no blocks"
        terminal.echo(f"Nothing to run: {found}.")
        return
    for line in render_run.sizes(rendered):
        terminal.echo(line)


def _knowledge(room_name: str, task: str | None = None) -> dict[str, Any]:
    """The room's knowledge graph from the hub, or one task's lens on it."""
    with _hub_session() as client:
        return room_memory.knowledge(client, room_name, task).to_dict()


def _say_learned(room_name: str, key: str) -> None:
    """One line on where a memory landed in the graph: its kind and task, and
    what it came from."""
    graph = _knowledge(room_name)
    nodes = {m["key"]: m for m in graph["memories"]}
    node = nodes.get(key)
    if not node:
        return
    titles = {t["key"]: t["title"] for t in graph["tasks"]}
    kind = node["kind"].replace("-", " ")
    where = f" in {escape(titles.get(node['task'], node['task']))}" if node.get("task") else ""
    state = " It's open." if node.get("open") else ""
    # Every kind (fact, finding, dead end, decision) takes "A".
    console.print(f"  [dim]A {kind}{where}.{state}[/dim]")
    sources = [nodes[k] for k in node.get("derived_from") or [] if k in nodes]
    if sources:
        came = ", ".join(f"{escape(s['title'])} ({escape(s['by'])})" for s in sources)
        console.print(f"  [dim]It came from {came}[/dim]")


@doc_ref(
    usage="mycelium memory graph [--task <task>]",
    desc=(
        "What the team learned: facts, findings, dead ends and decisions, each under "
        "what it came from, with who wrote it and whether it's still open. With "
        "<code>--task</code>, one task's lens: what it produced, and what those came "
        "from or fed elsewhere. Read it before you start on a task."
    ),
    group="memory",
)
@app.command(name="graph")
@in_room("room")
@emits_json("as_json")
def memory_graph(
    room: str | None = None,
    task: str | None = typer.Option(None, "--task", help="A task's key, to see it through"),
    as_json: bool = False,
) -> None:
    """What the team learned, each under what it came from."""
    from mycelium.knowledge_view import lines

    room_name = _get_active_room(room)
    graph = _knowledge(room_name, task)
    if as_json:
        _echo_json(graph)
        return
    for line in lines(graph, task):
        # What agents wrote is shown as written: no guessing at numbers or quotes.
        console.print(line, soft_wrap=True, highlight=False)


@doc_ref(
    usage="mycelium memory settle <key>",
    desc="Mark a fact or finding as holding, so it's no longer open.",
    group="memory",
)
@app.command(name="settle")
@in_room("room")
@acts_as("handle")
@emits_json("as_json")
def memory_settle(
    key: str = typer.Argument(..., help="The memory's key"),
    room: str | None = None,
    handle: str | None = None,
    as_json: bool = False,
) -> None:
    """Mark a memory as holding: it's no longer open."""
    room_name = _get_active_room(room)
    with _hub_session() as client:
        settled = room_memory.settle(client, room_name, key, handle)
    if as_json:
        _echo_json(settled.to_dict())
        return
    console.print(f"[green]✓[/green] Settled {escape(key)}")


@doc_ref(
    usage="mycelium memory get <key> [--version N] [--body]",
    desc=(
        "Read a memory by exact key from the hub. <code>--version</code> reads an "
        "earlier version (<code>mycelium memory history</code> lists them). "
        "<code>--body</code> prints only the text, exactly what <code>memory set</code> "
        "takes, so <code>get --body | set --file -</code> changes nothing."
    ),
    group="memory",
)
@app.command(name="get")
@in_room("room")
@emits_json("as_json")
def memory_get(
    key: str = typer.Argument(..., help="Memory key"),
    room: str | None = None,
    raw: bool = typer.Option(False, "--raw", help="Show the markdown form (frontmatter + body)"),
    expand: bool = typer.Option(
        False, "--expand", help="Expand ![[key]] transclusions inline from their source"
    ),
    version: int | None = typer.Option(
        None, "--version", min=1, help="Read this version instead of the current one"
    ),
    body: bool = typer.Option(
        False,
        "--body",
        help="Print only the text, exactly what `memory set` takes: no header, footer or frontmatter",
    ),
    as_json: bool = False,
) -> None:
    """Read a memory by key (from the hub).

    To edit a memory, read it with --body and write it back with --file, so
    nothing but your change goes into the new version:

        mycelium memory get context/plan --body > plan.md
        mycelium memory set context/plan --file plan.md
    """
    room_name = _get_active_room(room)
    if body and (raw or expand or as_json):
        console.print(
            "[red]Error:[/red] --body prints the text alone; leave out --raw, --expand and --json."
        )
        raise typer.Exit(1)
    if version is not None and expand:
        console.print("[red]Error:[/red] --expand reads the current version only.")
        raise typer.Exit(1)

    if expand:
        if as_json:
            _echo_json(_expanded(room_name, key).to_dict())
            return
        _print_expanded(room_name, key)
        return

    with _hub_session() as client:
        try:
            mem = (
                room_memory.read_memory(client, room_name, key)
                if version is None
                else room_memory.read_version(client, room_name, key, version)
            )
        except UnexpectedStatus as exc:
            if exc.status_code == 404:
                missing = key if version is None else f"version {version} of {key}"
                console.print(f"[red]Not found:[/red] {escape(missing)}")
                raise typer.Exit(1) from exc
            raise

    if as_json:
        _echo_json(mem.to_dict())
        return

    content = _value_text(mem.value)
    if body:
        # Plain stdout, not Rich: no markup, no wrapping, nothing added. A value
        # saved before `set` dropped a file's last newline still carries it.
        terminal.echo(content.rstrip("\n"))
        return

    if raw:
        console.print(
            serialize_memory(
                content,
                key=mem.key,
                created_by=mem.created_by,
                updated_by=_unset_to_none(mem.updated_by),
                version=mem.version,
                tags=_unset_to_none(mem.tags),
                created_at=mem.created_at,
                updated_at=mem.updated_at,
                extra_meta=_meta_dict(mem.meta) or None,
            ),
            markup=False,
            soft_wrap=True,
        )
        return

    thread = _unset_to_none(mem.episode)
    header = f"[cyan]{mem.key}[/cyan]  [dim]v{mem.version}  {mem.created_by}"
    console.print(
        f"{header}  thread {thread.rsplit(':', 1)[-1]}[/dim]" if thread else f"{header}[/dim]"
    )
    # The body is the author's text, not Rich markup: `[[key]]` links would vanish,
    # and Rich's wrapping would add line breaks the memory doesn't have.
    console.print(content, markup=False, soft_wrap=True)
    # Every memory a person wrote carries a thread, and nothing else in the CLI
    # says so — a reader who does not know the verb has no way to find it.
    if thread:
        console.print(f'\n[dim]discuss it: mycelium board send {mem.key} "…"[/dim]')


def _fetch_memories(room_name: str, prefix: str | None, limit: int) -> list[MemoryRead]:
    """Fetch a room's memories from the hub, newest-first as the hub orders them.

    Exits with a clear message when the room is unknown.
    """
    with _hub_session() as client:
        try:
            return room_memory.list_memories(client, room_name, prefix, limit)
        except UnexpectedStatus as exc:
            if exc.status_code == 404:
                console.print(
                    f"[red]Not found:[/red] room '{room_name}' does not exist on the hub "
                    f"at {_hub_url()}"
                )
                raise typer.Exit(1) from exc
            raise


@doc_ref(
    usage="mycelium memory ls [prefix/]",
    desc="List memories from the hub. Optional prefix filters by namespace.",
    group="memory",
)
@app.command(name="ls")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_ls(
    namespace: str | None = typer.Argument(
        None, help="Key prefix to filter by (e.g. 'position/' or 'decisions/')"
    ),
    room: str | None = None,
    prefix: str | None = typer.Option(
        None, "--prefix", "-p", help="Key prefix filter (same as positional arg)"
    ),
    limit: int = 100,
    as_json: bool = False,
) -> None:
    """List memories in a room (from the hub)."""
    prefix = namespace or prefix
    room_name = _get_active_room(room)

    entries = _fetch_memories(room_name, prefix, limit)
    if as_json:
        _echo_json([m.to_dict() for m in entries])
        return
    if not entries:
        console.print("[dim]No memories found[/dim]")
        return

    console.print(f"[bold]{room_name}[/bold] ({len(entries)} memories)\n")

    for mem in entries:
        ts = mem.updated_at.isoformat()[:16].replace("T", " ")
        console.print(f"[cyan]{mem.key}[/cyan]  [dim]v{mem.version}  {mem.created_by}  {ts}[/dim]")
        content = _value_text(mem.value)
        display = content[:120]
        if display:
            console.print(f"  {display}{'...' if len(content) > 120 else ''}")
        console.print()


@doc_ref(
    usage="mycelium memory search <query>",
    desc="Semantic search: finds memories by meaning using cosine similarity on local embeddings. Requires the backend API.",
    group="memory",
)
@app.command(name="search")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_search(
    query: str = typer.Argument(..., help="Natural language search query"),
    room: str | None = None,
    limit: int = 5,
    as_json: bool = False,
) -> None:
    """Semantic search over memories (via the backend API)."""
    room_name = _get_active_room(room)

    with _hub_session() as client:
        results = room_memory.search_memories(client, room_name, query, limit)

        if as_json:
            _echo_json([r.to_dict() for r in results])
            return

        if not results:
            console.print("[dim]No matching memories found[/dim]")
            return

        for r in results:
            mem = r.memory
            sim = r.similarity
            console.print(
                f"[cyan]{mem.key}[/cyan] [dim](similarity: {sim:.3f}, v{mem.version})[/dim]"
            )
            if mem.content_text:
                console.print(f"  {mem.content_text[:200]}")
            console.print()


# How a link failed to resolve, in words. The backend reports codes; only the
# CLI has to phrase them.
_LINK_ERRORS = {
    "not_found": "no such memory",
    "no_anchor": "no such section",
    "not_expandable": "target is not expandable",
    "cross_room": "cross-room links are not supported",
}


def _link_label(link: LinkRead) -> str:
    """The kind of edge a link is, for the right-hand column."""
    return link.relation or link.kind or "link"


def _link_target(link: LinkRead | TransclusionRead) -> str:
    """The link's target, with its section anchor when it has one."""
    return f"{link.target}#{link.anchor}" if link.anchor else link.target


@contextmanager
def _links_session(room_name: str) -> Iterator[Any]:
    """Yield a hub client for a link read, saying plainly what went wrong.

    A 404 is the room or the key; an unreachable hub, or any other refusal, is
    said as the hub's.
    """
    with typed_client(MyceliumConfig.load(), timeout=30) as client:
        try:
            yield client
        except UnexpectedStatus as exc:
            if exc.status_code == 404:  # noqa: PLR2004
                console.print(f"[red]Not found:[/red] room '{room_name}' or key on {_hub_url()}")
                raise typer.Exit(1) from exc
            console.print(
                f"[red]Error:[/red] can't reach the hub at {_hub_url()}: "
                f"HTTP {exc.status_code}: {hub_error_detail(exc.content)}"
            )
            raise typer.Exit(1) from exc
        except httpx.HTTPError as exc:
            console.print(f"[red]Error:[/red] can't reach the hub at {_hub_url()}: {exc}")
            raise typer.Exit(1) from exc


def _expanded(room_name: str, key: str) -> ExpandedMemoryRead:
    with _links_session(room_name) as client:
        return room_memory.expanded(client, room_name, key)


def _integrity(room_name: str) -> LinkIntegrityRead:
    with _links_session(room_name) as client:
        return room_memory.integrity(client, room_name)


def _links(room_name: str, key: str) -> MemoryLinksRead:
    with _links_session(room_name) as client:
        return room_memory.links(client, room_name, key)


def _print_expanded(room_name: str, key: str) -> None:
    """Print a memory's body with its transclusions pulled in.

    A marker that couldn't be expanded is left exactly as written and called out
    below the body, so a refused embed never reads as an empty definition.
    """
    data = _expanded(room_name, key)
    console.print(f"[cyan]{key}[/cyan]  [dim]expanded[/dim]")
    console.print(data.rendered, markup=False, soft_wrap=True)

    failed = [e for e in data.expansions if not e.expanded]
    if failed:
        console.print()
        for exp in failed:
            reason = _LINK_ERRORS.get(str(exp.error), str(exp.error))
            console.print(
                f"[yellow]Not expanded:[/yellow] [cyan]{_link_target(exp)}[/cyan]: {reason}"
            )


def _print_integrity(room_name: str) -> None:
    """Room-wide link health: broken links, orphans, roots, and leaves.

    Terminology:
    - orphan: no inbound links AND no outbound links — fully isolated.
    - root:   no inbound links but has outbound links — an entry point.
    - leaf:   has inbound links but no outbound links — a dead end.
    """
    report = _integrity(room_name)
    broken = report.broken
    orphans = report.orphans
    roots = report.roots
    leaves = report.leaves

    console.print(
        f"[bold]{room_name}[/bold]  [dim]{report.total_memories} memories, "
        f"{report.total_links} links[/dim]\n"
    )

    if broken:
        console.print(f"[yellow]Broken links ({len(broken)})[/yellow]")
        for link in broken:
            reason = _LINK_ERRORS.get(str(link.error), str(link.error))
            console.print(
                f"  [dim]{link.source or '?'}[/dim] → [cyan]{_link_target(link)}[/cyan]"
                f"  [red]{reason}[/red]"
            )
        console.print()
    else:
        console.print("[green]No broken links[/green]\n")

    if orphans:
        console.print(f"[yellow]Orphans ({len(orphans)})[/yellow]: no links in or out")
        for key in orphans:
            console.print(f"  [cyan]{key}[/cyan]")
        console.print()

    if roots:
        console.print(f"[dim]Roots ({len(roots)}): nothing links here yet[/dim]")
        for key in roots:
            console.print(f"  [cyan]{key}[/cyan]")
        console.print()

    if leaves:
        console.print(f"[dim]Leaves ({len(leaves)}): links arrive but go no further[/dim]")
        for key in leaves:
            console.print(f"  [cyan]{key}[/cyan]")


@doc_ref(
    usage="mycelium memory links <key> [--check]",
    desc="Show a memory's links: what it points at and what points back at it. Links are <code>myc://key</code> or <code>[[key]]</code> in the body, plus typed frontmatter relations (<code>supersedes</code>, <code>depends-on</code>, <code>part-of</code>, <code>relates-to</code>). <code>--check</code> reports broken links, orphans (no connections), roots (no inbound), and leaves (no outbound) across the whole room.",
    group="memory",
)
@app.command(name="links")
@in_room("room")
@emits_json("as_json")
def memory_links(
    key: str | None = typer.Argument(None, help="Memory key to inspect"),
    room: str | None = None,
    check: bool = typer.Option(
        False, "--check", help="Report broken links, orphans, roots, and leaves across the room"
    ),
    as_json: bool = False,
) -> None:
    """Show what a memory links to, and what links back to it.

    Backlinks are the point: before you change a memory, they tell you exactly
    which other memories depend on what it says.

    Examples:
        mycelium memory links decisions/db
        mycelium memory links --check
    """
    room_name = _get_active_room(room)

    if check:
        if as_json:
            _echo_json(_integrity(room_name).to_dict())
            return
        _print_integrity(room_name)
        return

    if not key:
        console.print("[red]Error:[/red] provide a memory key, or --check for the whole room.")
        raise typer.Exit(1)

    data = _links(room_name, key)
    if as_json:
        _echo_json(data.to_dict())
        return

    outbound = data.outbound
    backlinks = data.backlinks

    console.print(f"[bold cyan]{key}[/bold cyan]\n")

    if outbound:
        console.print("[dim]→ links to[/dim]")
        for link in outbound:
            ok = link.resolved
            mark = "[green]✓[/green]" if ok else "[red]✗[/red]"
            reason = "" if ok else f"  [red]{_LINK_ERRORS.get(str(link.error), '?')}[/red]"
            console.print(
                f"  {mark} [cyan]{_link_target(link)}[/cyan]"
                f"  [dim]{_link_label(link)}[/dim]{reason}"
            )
        console.print()
    else:
        console.print("[dim]→ links to nothing[/dim]\n")

    if backlinks:
        console.print(f"[dim]← referenced by ({len(backlinks)})[/dim]")
        for link in backlinks:
            console.print(f"  [cyan]{link.source or '?'}[/cyan]  [dim]{_link_label(link)}[/dim]")
    else:
        console.print("[dim]← referenced by nothing[/dim]")


@doc_ref(
    usage="mycelium memory rm <key> [--force]",
    desc=(
        "Delete a memory: removes the markdown file and search index entry. The hub "
        "retains its last version, so <code>mycelium memory restore</code> can bring it back."
    ),
    group="memory",
)
@app.command(name="rm")
@in_room("room")
@acts_as("handle", optional=True)
@confirms("force", also_force=True)
def memory_rm(
    key: str = typer.Argument(..., help="Memory key to delete"),
    room: str | None = None,
    handle: str | None = None,
    force: bool = False,
) -> None:
    """Delete a memory (removes both the file and search index).

    The hub retains the text it had: `mycelium memory history <key>` lists it
    and `mycelium memory restore <key> <version>` brings it back.
    """
    room_name = _get_active_room(room)

    if not force:
        confirm = typer.confirm(f"Delete memory '{key}' from room '{room_name}'?")
        if not confirm:
            raise typer.Exit(0)

    # Delete on the hub, which owns the store (file + index). No local copy exists.
    with _hub_session() as client:
        room_memory.delete_memory(client, room_name, key, by=handle)
        console.print(f"[green]Deleted:[/green] {key}")


def _size(nbytes: int, lines: int) -> str:
    """A body's size the way a person reads it."""
    amount = f"{nbytes} B" if nbytes < 1024 else f"{nbytes / 1024:.1f} KB"  # noqa: PLR2004
    return f"{amount}, {lines} line{'' if lines == 1 else 's'}"


def _when(stamp: Any) -> str:
    stamp = _unset_to_none(stamp)
    return stamp.strftime("%Y-%m-%d %H:%M") if stamp else ""


@doc_ref(
    usage="mycelium memory history <key>",
    desc=(
        "Every version of a memory the hub retained, oldest first: who wrote each, when, "
        "and its size. A deleted memory's last version is there too. Read one with "
        "<code>memory get --version</code>; bring one back with <code>memory restore</code>."
    ),
    group="memory",
)
@app.command(name="history")
@in_room("room")
@emits_json("as_json")
def memory_history(
    key: str = typer.Argument(..., help="Memory key"),
    room: str | None = None,
    as_json: bool = False,
) -> None:
    """List every version of a memory, oldest first."""
    room_name = _get_active_room(room)
    with _hub_session() as client:
        try:
            found = room_memory.history(client, room_name, key)
        except UnexpectedStatus as exc:
            if exc.status_code == 404:
                console.print(f"[red]Not found:[/red] {escape(key)} has no versions in {room_name}")
                raise typer.Exit(1) from exc
            raise
    if as_json:
        _echo_json(found.to_dict())
        return

    table = Table(box=None, pad_edge=False, show_edge=False)
    table.add_column("Version", justify="right")
    table.add_column("Written by")
    table.add_column("When")
    table.add_column("Size")
    table.add_column("Then")
    for v in found.versions:
        ended_by = _unset_to_none(v.ended_by)
        # A state this CLI doesn't know is shown as the hub sent it.
        state = str(v.state)
        if state == "current":
            then = "current"
        else:
            then = f"{state} by {ended_by}" if ended_by else state
            then += f" {_when(v.ended_at)}"
        table.add_row(
            f"v{v.version}",
            escape(_unset_to_none(v.by) or "?"),
            _when(v.at),
            _size(v.bytes_, v.lines),
            escape(then.strip()),
        )
    console.print(f"[cyan]{escape(key)}[/cyan]")
    console.print(table)
    console.print(f"\n[dim]read one:       mycelium memory get {escape(key)} --version N[/dim]")
    console.print(f"[dim]bring one back: mycelium memory restore {escape(key)} N[/dim]")


@doc_ref(
    usage="mycelium memory restore <key> <version>",
    desc=(
        "Write an earlier version's text back as the memory's newest version. Nothing "
        "in its history is rewritten, so the version it replaces can be restored too. "
        "A deleted memory comes back with the frontmatter and thread it had."
    ),
    group="memory",
)
@app.command(name="restore")
@in_room("room")
@acts_as("handle")
@emits_json("as_json")
def memory_restore(
    key: str = typer.Argument(..., help="Memory key"),
    version: int = typer.Argument(..., min=1, help="The version whose text to write back"),
    room: str | None = None,
    handle: str | None = None,
    as_json: bool = False,
) -> None:
    """Write an earlier version of a memory back as its newest version."""
    room_name = _get_active_room(room)
    with _hub_session() as client:
        try:
            restored = room_memory.restore(client, room_name, key, version, handle or "")
        except UnexpectedStatus as exc:
            if exc.status_code in (404, 409):  # noqa: PLR2004
                said = hub_error_detail(exc.content) or f"HTTP {exc.status_code}"
                console.print(f"[red]Error:[/red] {escape(said)}")
                raise typer.Exit(1) from exc
            raise
    if as_json:
        _echo_json(restored.to_dict())
        return
    console.print(
        f"[green]Restored:[/green] {room_name}/{escape(key)} has v{version}'s text "
        f"again, as v{restored.version}"
    )


@doc_ref(
    usage="mycelium memory reindex",
    desc="Re-index the room into the local JSONL search index. Run after editing memory files outside the CLI.",
    group="memory",
)
@app.command(name="reindex")
@in_room("room")
def memory_reindex(
    room: str | None = None,
) -> None:
    """Re-index the room into the local JSONL search index.

    Run after editing memory files outside the CLI to update search.
    """
    room_name = _get_active_room(room)
    cfg = MyceliumConfig.load()

    console.print(f"[dim]Re-indexing {room_name}...[/dim]")
    stats = _reindex(cfg, room_name)
    if stats is None:
        console.print(f"[red]Error:[/red] the hub didn't reindex {room_name}")
        raise typer.Exit(1)
    console.print(f"[green]Re-indexed:[/green] {stats.indexed} memories")
    if stats.errors:
        console.print(f"[yellow]Errors:[/yellow] {stats.errors}")


def _reindex(cfg: MyceliumConfig, room_name: str) -> RoomReindexRead | None:
    """Have the hub rebuild the room's search index: what it did, or ``None``
    when it refused."""
    with typed_client(cfg, timeout=120) as client:
        return rooms.reindex(client, room_name)


@doc_ref(
    usage="mycelium memory subscribe <pattern> [-H <handle>]",
    desc="Subscribe to memory change notifications matching a glob pattern.",
    group="memory",
)
@app.command(name="subscribe")
@in_room("room")
@acts_as("handle")
def memory_subscribe(
    pattern: str = typer.Argument(..., help="Key glob pattern (e.g. 'project/*')"),
    room: str | None = None,
    handle: str | None = None,
) -> None:
    """Subscribe to memory change notifications."""
    room_name = _get_active_room(room)
    handle = identity.resolve_actor(MyceliumConfig.load(), override=handle)

    with _get_client() as client:
        result = room_memory.subscribe(client, room_name, pattern, handle)
        console.print(f"[green]Subscribed:[/green] {pattern} (id: {str(result.id)[:8]}...)")


# ── Structured memory commands ───────────────────────────────────────────────


def _list_by_category(category: str, room: str | None, limit: int, *, as_json: bool) -> None:
    """Shared implementation for category-filtered listing; reads from the hub."""
    room_name = _get_active_room(room)
    prefix = f"{category}/"

    entries = _fetch_memories(room_name, prefix, limit)
    if as_json:
        _echo_json([m.to_dict() for m in entries])
        return
    if not entries:
        console.print(f"[dim]No {category} memories found[/dim]")
        return

    table = Table(title=f"{room_name}: {category}", show_lines=False)
    table.add_column("Key", style="cyan", no_wrap=True)
    table.add_column("Value", max_width=80)
    table.add_column("By", style="dim")
    table.add_column("Updated", style="dim")

    for mem in entries:
        short_key = mem.key.removeprefix(prefix)
        display = _value_text(mem.value)[:80]
        ts = mem.updated_at.isoformat()[:16].replace("T", " ")
        table.add_row(short_key, display, mem.created_by, ts)

    console.print(table)


@doc_ref(
    usage="mycelium memory status",
    desc="Show current status: filters to <code>status/*</code> memories as a table.",
    group="memory",
)
@app.command(name="status")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_status(room: str | None = None, limit: int = 100, as_json: bool = False) -> None:
    """Show current status of everything (filters to status/* memories)."""
    _list_by_category("status", room, limit, as_json=as_json)


@doc_ref(
    usage="mycelium memory work",
    desc="Show the room's tasks: filters to <code>work/*</code> memories, one per task, as a table.",
    group="memory",
)
@app.command(name="work")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_work(room: str | None = None, limit: int = 100, as_json: bool = False) -> None:
    """Show the room's tasks (filters to work/* memories, one per task)."""
    _list_by_category("work", room, limit, as_json=as_json)


@doc_ref(
    usage="mycelium memory decisions",
    desc="Show why choices were made: filters to <code>decisions/*</code> memories as a table.",
    group="memory",
)
@app.command(name="decisions")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_decisions(room: str | None = None, limit: int = 100, as_json: bool = False) -> None:
    """Show why choices were made (filters to decisions/* memories)."""
    _list_by_category("decisions", room, limit, as_json=as_json)


@doc_ref(
    usage="mycelium memory context",
    desc="Show background and preferences: filters to <code>context/*</code> memories as a table.",
    group="memory",
)
@app.command(name="context")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_context(room: str | None = None, limit: int = 100, as_json: bool = False) -> None:
    """Show background and preferences (filters to context/* memories)."""
    _list_by_category("context", room, limit, as_json=as_json)


@doc_ref(
    usage="mycelium memory procedures",
    desc="Show reusable how-to steps: filters to <code>procedures/*</code> memories as a table.",
    group="memory",
)
@app.command(name="procedures")
@in_room("room")
@paged("limit")
@emits_json("as_json")
def memory_procedures(room: str | None = None, limit: int = 100, as_json: bool = False) -> None:
    """Show reusable how-to procedures (filters to procedures/* memories)."""
    _list_by_category("procedures", room, limit, as_json=as_json)


# ── Sync commands ────────────────────────────────────────────────────────────


@doc_ref(
    usage="mycelium sync [--no-reindex]",
    desc="Sync the active room with the backend: fetch all memories from the API and write them locally.",
    group="other",
)
@app.command(name="sync")
@in_room("room")
def memory_sync(
    room: str | None = None,
    no_reindex: bool = typer.Option(False, "--no-reindex", help="Skip re-indexing after sync"),
) -> None:
    """Sync room files from the backend API, fetching all memories and writing local copies.

    Use this to pull the latest room state from a remote backend instance.

    Examples:
        mycelium sync           # fetch all memories + reindex
        mycelium sync --no-reindex
    """
    room_name = _get_active_room(room)
    cfg = MyceliumConfig.load()

    from mycelium.filesystem import get_mycelium_dir

    etag_file = get_mycelium_dir() / "rooms" / room_name / ".sync-etag"
    seen = etag_file.read_text().strip() if etag_file.exists() else None

    console.print(f"[dim]Syncing {room_name} from {cfg.server.api_url}...[/dim]")

    try:
        with typed_client(cfg, timeout=60, raise_on_unexpected_status=False) as client:
            memories, etag = room_memory.changed_since(client, room_name, seen)
    except UnexpectedStatus as e:
        detail = hub_error_detail(e.content) or f"HTTP {e.status_code}"
        console.print(f"[red]Error:[/red] {detail}")
        raise typer.Exit(1) from None

    if memories is None:
        console.print("[dim]Already up to date[/dim]")
        return

    # Persist ETag for next sync
    if etag:
        etag_file.parent.mkdir(parents=True, exist_ok=True)
        etag_file.write_text(etag)

    if not memories:
        console.print("[dim]No memories to sync[/dim]")
        return

    written, skipped = write_hub_memories(get_room_dir(room_name), memories)
    for why in skipped:
        console.print(f"[yellow]Skipped:[/yellow] {why}")
    console.print(f"[green]Synced:[/green] {written} memories")

    if not no_reindex:
        try:
            stats = _reindex(cfg, room_name)
        except Exception as e:
            console.print(f"[yellow]Warning:[/yellow] reindex failed: {e}")
        else:
            if stats is None:
                console.print("[yellow]Warning:[/yellow] reindex failed: the hub refused")
            else:
                console.print(f"[green]Re-indexed:[/green] {stats.indexed} memories")
