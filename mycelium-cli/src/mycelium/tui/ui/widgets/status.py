# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The status line's widget; what it says is :mod:`...render.status`'s."""

from __future__ import annotations

from textual.widgets import Static

from mycelium.tui.render.palette import Palette
from mycelium.tui.render.status import Here, line


class Status(Static):
    def show(self, here: Here, palette: Palette) -> None:
        self.update(line(here, palette))
