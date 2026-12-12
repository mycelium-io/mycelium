# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Finding a memory's structured blocks in its markdown.

A block is a fenced code block whose info string names it::

    ```mycelium-render
    type: git-tree
    range: main..HEAD
    ```

Its body is ``key: value`` lines, then (for a ``check`` or a ``follow-up``)
any free text. ``source`` is the body exactly as written: it is how a frozen
entry and a reader's tick find their block again, so nothing here changes it.
The fence names and fields are frozen in ``contracts/render-blocks.json``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

#: A block whose command runs once on save.
RENDER_FENCE = "mycelium-render"
#: Blocks the reader acts on; nothing runs.
CHECK_FENCE = "mycelium-check"
FOLLOW_UP_FENCE = "mycelium-follow-up"
FENCES = (RENDER_FENCE, CHECK_FENCE, FOLLOW_UP_FENCE)

#: The frontmatter key the frozen render entries go under.
FROZEN_KEY = "mycelium-render"
#: The frontmatter key a reader's tick or filed task goes under. The CLI never
#: writes it; a save leaves it as it was.
ACTIONS_KEY = "mycelium-actions"

_OPEN = re.compile(r"^(?P<fence>`{3,}|~{3,})\s*(?P<info>[^\s`]*)")
_FIELD = re.compile(r"^(?P<key>[A-Za-z][\w-]*)\s*:\s*(?P<value>.*)$")


class BlockError(ValueError):
    """A block the save can't use: it names the block and what's wrong."""


@dataclass
class Block:
    """One structured block, as written."""

    fence: str
    source: str
    number: int  # 1-based, among the memory's blocks, for messages
    fields: dict[str, str] = field(default_factory=dict)
    text: str = ""

    @property
    def kind(self) -> str:
        """``check``, ``follow-up``, or a render block's ``type``."""
        if self.fence == CHECK_FENCE:
            return "check"
        if self.fence == FOLLOW_UP_FENCE:
            return "follow-up"
        return self.fields.get("type", "")

    @property
    def label(self) -> str:
        """How a message names it: its number and kind."""
        return f"block {self.number} ({self.kind or self.fence})"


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
        if info in FENCES:
            source = "\n".join(lines[i + 1 : end])
            fields, text = _parse_body(source)
            out.append(Block(info, source, len(out) + 1, fields, text))
        i = end + 1
    return out


def check_interactive(block: Block) -> None:
    """A ``check`` names who it's for and what to confirm; a ``follow-up``
    names who it's for and its title."""
    who = block.fields.get("for", "").lstrip("@")
    if not who:
        msg = f"{block.label} needs `for:`, the handle of who it's for"
        raise BlockError(msg)
    if block.fence == CHECK_FENCE and not block.text:
        msg = f"{block.label} needs the thing to confirm, on the lines after `for:`"
        raise BlockError(msg)
    if block.fence == FOLLOW_UP_FENCE and not block.fields.get("title"):
        msg = f"{block.label} needs `title:`, the task it would file"
        raise BlockError(msg)
