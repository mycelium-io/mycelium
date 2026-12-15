# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Finding a memory's structured blocks in its markdown.

A block is a fenced code block whose info string is ``mycelium-render``::

    ```mycelium-render
    type: git-tree
    range: main..HEAD
    ```

Its body is ``key: value`` lines, then (for a ``check`` or a ``follow-up``)
any free text. A ``check`` or a ``follow-up`` is for the reader: nothing runs
and nothing is frozen for it, which is how a reader tells it from a block not
rendered yet. ``source`` is the body exactly as written: it is how a frozen
entry and a reader's tick find their block again, so nothing here changes it.
The fence, types and fields are frozen in ``contracts/render-blocks.json``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: The fence every structured block is written in.
RENDER_FENCE = "mycelium-render"

#: The types a reader acts on; they never run.
INTERACTIVE = ("check", "follow-up")

#: The frontmatter key the frozen render entries go under.
FROZEN_KEY = "mycelium-render"
#: The frontmatter key a reader's tick or filed task goes under. The CLI never
#: writes it; a save leaves it as it was.
ACTIONS_KEY = "mycelium-blocks"

_OPEN = re.compile(r"^(?P<fence>`{3,}|~{3,})\s*(?P<info>[^\s`]*)")
_FIELD = re.compile(r"^(?P<key>[A-Za-z][\w-]*)\s*:\s*(?P<value>.*)$")


class BlockError(ValueError):
    """A block the save can't use: it names the block and what's wrong."""


@dataclass
class Block:
    """One structured block, as written."""

    source: str
    number: int  # 1-based, among the memory's blocks, for messages
    fields: dict[str, str] = field(default_factory=dict)
    rest: str = ""  # the free text after the fields

    @property
    def kind(self) -> str:
        """The block's ``type``."""
        return self.fields.get("type", "")

    @property
    def interactive(self) -> bool:
        return self.kind in INTERACTIVE

    @property
    def text(self) -> str:
        """A check's thing to confirm, or a follow-up's description: its
        ``text:`` field, else the lines after the fields."""
        return self.fields.get("text") or self.rest

    @property
    def label(self) -> str:
        """How a message names it: its number and type."""
        return f"block {self.number} ({self.kind or 'no type'})"


def _parse_body(body: str) -> tuple[dict[str, str], str]:
    """``key: value`` lines up to the first line that isn't one, then the
    rest as free text."""
    fields: dict[str, str] = {}
    lines = body.split("\n")
    i = 0
    while i < len(lines) and (m := _FIELD.match(lines[i].strip())):
        fields[m.group("key").lower()] = m.group("value").strip()
        i += 1
    return fields, "\n".join(lines[i:]).strip()


def find_blocks(markdown: str) -> list[Block]:
    """Every structured block in ``markdown``, in order. Other fences, and
    anything inside them, are left alone."""
    out: list[Block] = []
    lines = markdown.split("\n")
    i = 0
    while i < len(lines):
        m = _OPEN.match(lines[i])
        if not m:
            i += 1
            continue
        fence, info = m.group("fence"), m.group("info").lower()
        closing = re.compile(rf"^{re.escape(fence[0])}{{{len(fence)},}}\s*$")
        end = next((j for j in range(i + 1, len(lines)) if closing.match(lines[j])), len(lines))
        if info == RENDER_FENCE:
            source = "\n".join(lines[i + 1 : end])
            fields, rest = _parse_body(source)
            out.append(Block(source, len(out) + 1, fields, rest))
        i = end + 1
    return out


def check_interactive(block: Block) -> None:
    """A ``check`` names who it's for and what to confirm; a ``follow-up``
    names who it's for and its title."""
    if not block.fields.get("for", "").lstrip("@"):
        msg = f"{block.label} needs `for:`, the handle of who it's for"
        raise BlockError(msg)
    if block.kind == "check" and not block.text:
        msg = f"{block.label} needs `text:`, the thing to confirm"
        raise BlockError(msg)
    if block.kind == "follow-up" and not block.fields.get("title"):
        msg = f"{block.label} needs `title:`, the task it would file"
        raise BlockError(msg)
