# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The question asked before an act that can't be taken back in a key:
stopping or unregistering an agent, removing a person, deleting a schedule,
and starting one or saving a schedule from the composer.
:class:`~..ui.screens.confirm.ConfirmScreen` asks it."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Asking:
    title: str
    #: What happens, in the app's words where it has them.
    says: str
    #: The button that does it.
    does: str
    #: A box to tick for something more, ticked to start with, as the app's
    #: "Also stop it on <machine>" when unregistering an agent; None for none.
    also: str | None = None
    #: Whether the act undoes something (drawn red): stopping, removing. One
    #: that starts something is asked about just as firmly, but isn't red.
    danger: bool = True


@dataclass(frozen=True)
class Yes:
    """The act's button was pressed; ``also`` says whether its box was ticked."""

    also: bool = False
