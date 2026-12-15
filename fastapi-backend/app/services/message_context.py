# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Message context: where a message was sent from.

A tool posting as its person can attach a ``mycelium-context`` block to the
message, with one ``key: value`` per line, so an agent can go where the person
was. The block is the message's own text: the hub stores and serves it as
written, and agents read it as written. What the hub does with it is keep it
whole: the wake digest cuts a long message on a line (``wake_digest``), and
cutting through this block would hand the agent half an address.

The fence name and the reserved keys are frozen in
``contracts/message-context.json``, which the app reads the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: The fence's info string.
FENCE = "mycelium-context"
#: The keys Mycelium reads. Every other key is the tool's own.
RESERVED = ("ref", "label", "url", "agents")

_OPEN = re.compile(r"^(`{3,}|~{3,})(.*)$")
_LINE = re.compile(r"^([A-Za-z][\w-]*)\s*:\s*(.*)$")
_REF = re.compile(r"^([A-Za-z][\w-]*):(\S+)$")


@dataclass(frozen=True)
class Context:
    """A message's context block, read."""

    ref: str
    scheme: str
    id: str
    label: str
    url: str | None
    agents: str | None
    fields: list[tuple[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class Split:
    """A message's text with its context block taken out: the prose, the block
    as it was written (fences included), and what the block says. ``block`` and
    ``context`` are None when the message has no context."""

    prose: str
    block: str | None
    context: Context | None


def _web(value: str) -> str | None:
    return value if re.match(r"^https?://\S+$", value, re.IGNORECASE) else None


def parse(body: str) -> Context | None:
    """The block's context, or None when it has no ``ref`` that's a ``scheme:id``."""
    values: dict[str, str] = {}
    fields: list[tuple[str, str]] = []
    for raw in body.split("\n"):
        m = _LINE.match(raw.strip())
        if not m or not m.group(2).strip():
            continue
        key, value = m.group(1), m.group(2).strip()
        if key.lower() in RESERVED:
            values.setdefault(key.lower(), value)
        else:
            fields.append((key, value))
    ref = values.get("ref")
    r = _REF.match(ref) if ref else None
    if not ref or not r:
        return None
    id_ = r.group(2)
    last = [part for part in id_.split("/") if part]
    return Context(
        ref=ref,
        scheme=r.group(1),
        id=id_,
        label=values.get("label") or (last[-1] if last else id_),
        url=_web(values["url"]) if "url" in values else None,
        agents=values.get("agents"),
        fields=fields,
    )


def split(text: str) -> Split:
    """``text`` with its first top-level context block taken out. A block
    quoted inside another fence is code, and a block without a valid ``ref``
    isn't context; either way the text comes back as it was."""
    lines = text.split("\n")
    outer: tuple[str, int] | None = None
    i = 0
    while i < len(lines):
        m = _OPEN.match(lines[i])
        if not m:
            i += 1
            continue
        mark, info = m.group(1), m.group(2).strip()
        if outer is not None:
            if mark[0] == outer[0] and len(mark) >= outer[1] and not info:
                outer = None
            i += 1
            continue
        if info != FENCE:
            outer = (mark[0], len(mark))
            i += 1
            continue
        # A context fence at the top level: read to its close.
        end = next(
            (
                j
                for j in range(i + 1, len(lines))
                if (c := _OPEN.match(lines[j]))
                and c.group(1)[0] == mark[0]
                and len(c.group(1)) >= len(mark)
                and not c.group(2).strip()
            ),
            None,
        )
        if end is None:
            break
        body = "\n".join(lines[i + 1 : end])
        context = parse(body)
        if context is None:
            break
        prose = "\n".join(lines[:i] + lines[end + 1 :])
        prose = re.sub(r"\n{3,}", "\n\n", prose).strip()
        return Split(prose=prose, block="\n".join(lines[i : end + 1]), context=context)
    return Split(prose=text, block=None, context=None)
