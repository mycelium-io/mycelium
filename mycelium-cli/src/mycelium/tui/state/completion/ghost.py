# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the composer shows, faint, after the cursor while its list is open:
the rest of the lit offer, so ``@`` with ``@lead`` lit shows ``lead``, and
``@bu`` with ``@builder`` lit shows ``ilder``. It's never part of the draft.

Only an offer that begins with what's typed has a rest to show. A memory is
offered for a key that holds what's typed anywhere in it, so ``[[pay`` lit on
``[[reviews/payments]]`` shows nothing, rather than a ghost that isn't what
tab would put in. What already follows the cursor in the word counts too: in
``[[rev|]]`` (the cursor at ``|``), lit on ``[[reviews/x]]``, the ghost is
``iews/x``, between the two.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mycelium.tui.state.completion.typing import Offer, Typing


def rest(text: str, cursor: int, typing: Typing, offer: Offer | None) -> str:
    """What of ``offer`` isn't typed yet at ``cursor``, or ``""`` when it
    doesn't fit what's typed around the cursor (letter case aside, as the
    list matches)."""
    if offer is None:
        return ""
    before = text[typing.start : cursor].lower()
    after = text[cursor : typing.end].lower()
    insert = offer.insert
    fits = (
        len(insert) >= len(before) + len(after)
        and insert.lower().startswith(before)
        and insert.lower().endswith(after)
    )
    if not fits:
        return ""
    return insert[len(before) : len(insert) - len(after)].split("\n", 1)[0]
