# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The hub's memory reads, turned into what the memory peek and its picker
hold (:mod:`..state.memory`): the room's memories as a list shows them
(``GET /memory/summaries``), and one memory with its links (``GET
/memory/{key}``, ``GET /links``), read as the app's memory page reads them.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from mycelium.tui.data.blocks import frozen, interactive
from mycelium.tui.data.reads import unset
from mycelium.tui.state.memory import Link, Listing, Page, Upload
from mycelium.tui.state.model import Handle, MemoryKey

if TYPE_CHECKING:
    from mycelium_backend_client.models import (
        LinkRead,
        MemoryLinksRead,
        MemoryRead,
        MemorySummaryRead,
        UploadListResponse,
    )


def listings(summaries: list[MemorySummaryRead]) -> list[Listing]:
    """The room's memories, the one written last first."""
    listed = [
        Listing(
            MemoryKey(s.key),
            s.title,
            s.updated_at,
            _handle(unset(s.updated_by) or s.created_by),
            s.version,
        )
        for s in summaries
    ]
    return sorted(listed, key=lambda m: m.updated_at, reverse=True)


def uploads(listed: UploadListResponse) -> list[Upload]:
    """The room's files, the one put there last first."""
    got = [
        Upload(MemoryKey(u.key), u.filename, u.kind, u.size, _handle(u.created_by), u.created_at)
        for u in listed.uploads
    ]
    return sorted(got, key=lambda u: u.at, reverse=True)


def page(memory: MemoryRead, links: MemoryLinksRead | None) -> Page:
    """One memory, and its links when the hub said them."""
    meta = meta_of(memory)
    return Page(
        key=MemoryKey(memory.key),
        text=text_of(memory),
        version=memory.version,
        by=_handle(unset(memory.updated_by) or memory.created_by),
        updated_at=memory.updated_at,
        tags=tuple(unset(memory.tags) or ()),
        outbound=tuple(_outbound(link) for link in links.outbound) if links else (),
        backlinks=tuple(_backlink(link) for link in links.backlinks) if links else (),
        blocks=frozen.blocks(meta),
        acted=interactive.acted(meta),
    )


def text_of(memory: MemoryRead) -> str:
    """What the page says: its text, or a structured value as JSON, as the
    app shows one (a fenced block, so it's drawn as code)."""
    said = unset(memory.content_text)
    if isinstance(said, str) and said:
        return said
    if isinstance(memory.value, str):
        return memory.value
    return "```json\n" + json.dumps(memory.value.to_dict(), indent=2) + "\n```"


def meta_of(memory: MemoryRead) -> dict[str, Any]:
    """The memory's frontmatter the store doesn't manage; empty when unset."""
    meta = unset(memory.meta)
    return meta.to_dict() if meta is not None else {}


def _outbound(link: LinkRead) -> Link:
    label = f"{link.target}#{link.anchor}" if link.anchor else link.target
    error = None if link.resolved and not link.error else _said(link.error)
    return Link(MemoryKey(link.target), label, link.relation or link.kind, error)


def _backlink(link: LinkRead) -> Link:
    source = link.source or link.target
    return Link(MemoryKey(source), source, link.relation or link.kind)


def _said(error: str | None) -> str:
    """Why a link goes nowhere, in words: the hub says ``not_found``."""
    return "no such memory" if error in (None, "not_found") else error.replace("_", " ")


def _handle(value: str | None) -> Handle | None:
    return Handle(value.removeprefix("@")) if value else None
