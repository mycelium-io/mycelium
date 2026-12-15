# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The person's own links: ``[links]`` in this computer's config file, where a
``scheme:id`` opens (:func:`..state.links.href`).

Read the way the desktop app reads them: which entries can be used is
:func:`mycelium.desktop.links.read_links`'s to say, and an entry it leaves out
opens nothing. Nothing here comes from a room or the hub.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


def local(path: Path | None = None) -> Mapping[str, str]:
    """``[links]`` as the config file (this computer's, unless ``path`` names
    another) says now; nothing when it can't be read."""
    from mycelium.config import MyceliumConfig
    from mycelium.desktop.links import read_links

    try:
        raw = MyceliumConfig.load(path).links
    except Exception:  # noqa: BLE001 - a config that won't load links nothing
        return {}
    return read_links(raw)[0]
