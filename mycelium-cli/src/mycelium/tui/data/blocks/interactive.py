# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What readers did with a memory's checks and follow-ups
(:mod:`..state.blocks.interactive`): who ticked a check, and the task a
follow-up was filed as.

It's kept in the memory's frontmatter beside the frozen blocks, under its
own key: one entry per acted-on block, matched to its fence by ``kind`` and
the fence's text (contracts/render-blocks.json, ``interactive``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mycelium.tui.data.blocks.values import handle, items, obj, text, time
from mycelium.tui.state.blocks.interactive import FENCES, Acted, Filed, Ticked
from mycelium.tui.state.blocks.model import BlockRef, source_key

#: The frontmatter key a reader's ticks and filed tasks are kept under.
KEY = "mycelium-actions"


def acted(meta: Mapping[str, Any]) -> dict[BlockRef, Acted]:
    """What readers did, by the block it was done to. An entry with no
    reader, an unknown kind or a filed one with no task is left out."""
    out: dict[BlockRef, Acted] = {}
    for entry in items(meta.get(KEY)):
        found = obj(entry)
        source, kind = text(found.get("source")), text(found.get("kind"))
        by = handle(found.get("by"))
        if source is None or kind not in FENCES or by is None:
            continue
        at = time(found.get("at"))
        ref = BlockRef(FENCES[kind], source_key(source))
        if kind == "check":
            out[ref] = Acted(ticked=Ticked(by, at))
        elif task := text(found.get("task")):
            out[ref] = Acted(filed=Filed(task, by, at))
    return out
