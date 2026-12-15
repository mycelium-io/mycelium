# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Message context: where a message was sent from.

A tool posting as its person attaches it as a ``mycelium-context`` block, one
``key: value`` per line, so an agent can go where the person was::

    ```mycelium-context
    ref: geumul:furniture-studio/scene/kitchen
    label: Kitchen scene
    ```

Agents read the block as written. A person's view takes it out of the drawn
text and shows it as a chip under the message. The fence, the reserved keys and
how a message splits are frozen in ``contracts/message-context.json``; the hub
reads it in ``app/services/message_context.py`` and the app in
``lib/message-context.ts``. This is the CLI's copy, asserted in
``tests/test_message_context_contract.py``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FENCE = "mycelium-context"

#: The keys Mycelium reads. Every other key is the tool's own.
RESERVED = ("ref", "label", "url", "agents")

_OPEN = re.compile(r"^(`{3,}|~{3,})(.*)$")
_LINE = re.compile(r"^([A-Za-z][\w-]*)\s*:\s*(.*)$")
_REF = re.compile(r"^([A-Za-z][\w-]*):(\S+)$")
_WEB = re.compile(r"^https?://\S+$", re.IGNORECASE)
_GAPS = re.compile(r"\n{3,}")


@dataclass(frozen=True)
class Context:
    """Where a message was sent from."""

    ref: str
    scheme: str
    id: str
    #: The place's name: the tool's ``label``, or the last part of the id.
    label: str
    #: The place's address, http or https only.
    url: str | None = None
    #: A hint for agents, shown to people only in the raw block.
    agents: str | None = None
    #: The tool's own keys, in the order written.
    fields: tuple[tuple[str, str], ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Split:
    """A message with its context block taken out."""

    #: The text people read.
    prose: str
    #: The block as written, fences included.
    block: str | None = None
    context: Context | None = None


def parse(body: str) -> Context | None:
    """The block's context, or None when it has no ``ref`` that's a ``scheme:id``."""
    values: dict[str, str] = {}
    fields: list[tuple[str, str]] = []
    for raw in body.split("\n"):
        found = _LINE.match(raw.strip())
        if not found or not found.group(2).strip():
            continue
        key, value = found.group(1), found.group(2).strip()
        if key.lower() in RESERVED:
            values.setdefault(key.lower(), value)
        else:
            fields.append((key, value))
    ref = values.get("ref")
    parts = _REF.match(ref) if ref else None
    if ref is None or parts is None:
        return None
    ident = parts.group(2)
    last = [p for p in ident.split("/") if p]
    url = values.get("url")
    return Context(
        ref=ref,
        scheme=parts.group(1),
        id=ident,
        label=values.get("label") or (last[-1] if last else ident),
        url=url if url and _WEB.match(url) else None,
        agents=values.get("agents"),
        fields=tuple(fields),
    )


def split(text: str) -> Split:
    """``text`` with its first top-level context block taken out.

    A block quoted inside another fence is code, and one without a valid
    ``ref`` isn't context: either way the text comes back as it was.
    """
    lines = text.split("\n")
    outer: tuple[str, int] | None = None
    for i, line in enumerate(lines):
        opened = _OPEN.match(line)
        if not opened:
            continue
        mark, info = opened.group(1), opened.group(2).strip()
        if outer is not None:
            if mark[0] == outer[0] and len(mark) >= outer[1] and not info:
                outer = None
            continue
        if info != FENCE:
            outer = (mark[0], len(mark))
            continue
        end = next(
            (
                j
                for j in range(i + 1, len(lines))
                if (close := _OPEN.match(lines[j]))
                and close.group(1)[0] == mark[0]
                and len(close.group(1)) >= len(mark)
                and not close.group(2).strip()
            ),
            -1,
        )
        if end < 0:
            break
        context = parse("\n".join(lines[i + 1 : end]))
        if context is None:
            break
        prose = _GAPS.sub("\n\n", "\n".join(lines[:i] + lines[end + 1 :])).strip()
        return Split(prose, "\n".join(lines[i : end + 1]), context)
    return Split(text)
