# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The question asked before an act that can't be taken back in a key:
stopping or unregistering an agent, removing a person, deleting a schedule.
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
