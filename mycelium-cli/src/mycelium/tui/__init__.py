# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""`mycelium tui`: a room's chat in the terminal, built on Textual.

Optional: Textual comes with the `tui` extra (`mycelium-cli[tui]`), so the CLI
and its binary don't carry it. Import :mod:`mycelium.tui.app` only once
:func:`available` says Textual is there.
"""

from __future__ import annotations

import importlib.util


def available() -> bool:
    """Whether Textual is installed."""
    return importlib.util.find_spec("textual") is not None
