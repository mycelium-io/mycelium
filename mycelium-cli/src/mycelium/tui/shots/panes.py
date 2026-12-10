# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The terminals the shots show: invented, so a shot never reads one off the
machine it runs on (:class:`~..members.Panes`)."""

from __future__ import annotations

from mycelium.tui.data.panes import NOT_HERE, Screen

#: An agent's terminal, made up for the mock's ``checkout`` room.
SCREENS = {
    ("checkout", "builder"): "\n".join(
        (
            "> Add a test for a timeout after the charge but before the reply.",
            "",
            "● Reading tests/test_refunds.py",
            "● Editing tests/test_refunds.py",
            "  + def test_timeout_after_charge_is_refunded(stripe, clock):",
            "  +     order = place_order(stripe, total=1450)",
            "  +     clock.advance(seconds=31)",
            "  +     assert stripe.refunds_for(order) == [1450]",
            "● Running pytest tests/test_refunds.py -q",
            "  42 passed in 3.1s",
            "",
            "● The timeout case is covered: a charge with no reply in 30s is refunded.",
            "",
            "> ",
        )
    ),
}


class StandIn:
    def here(self, room: str, handle: str) -> bool:
        return (room, handle) in SCREENS

    def screen(self, room: str, handle: str) -> Screen:
        text = SCREENS.get((room, handle))
        return Screen(text) if text is not None else Screen(None, NOT_HERE)
