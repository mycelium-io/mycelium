# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What readers did with a memory's checks and follow-ups
(:mod:`..state.blocks.interactive`): who ticked a check, and the task a
follow-up was filed as.

It's kept in the memory's frontmatter beside the frozen blocks, under its
own key: one entry per acted-on block, matched to its fence by the fence's
text (contracts/render-blocks.json, ``interactive``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from mycelium.tui.data.blocks.values import count, handle, items, obj, text, time
from mycelium.tui.state.blocks.interactive import Acted, Filed, Ticked
from mycelium.tui.state.blocks.model import source_key

#: The frontmatter key a reader's ticks and filed tasks are kept under.
KEY = "mycelium-blocks"


def acted(meta: Mapping[str, Any]) -> dict[str, Acted]:
    """What readers did, by the fence's text (:func:`source_key`)."""
    out: dict[str, Acted] = {}
    for entry in items(meta.get(KEY)):
        found = obj(entry)
        source = text(found.get("source"))
        if source is None:
            continue
        out[source_key(source)] = Acted(_ticked(found.get("checked")), _filed(found.get("filed")))
    return out


def _ticked(value: Any) -> Ticked | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    by = handle(found.get("by"))
    if by is None:
        return None
    return Ticked(by, time(found.get("at")), count(found.get("version")))


def _filed(value: Any) -> Filed | None:  # noqa: ANN401 - room-written JSON
    found = obj(value)
    key = text(found.get("key"))
    if not key:
        return None
    return Filed(key, handle(found.get("by")), time(found.get("at")))
