# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The person's own links: ``[links]`` in this computer's config file.

Each entry names a scheme and the address a ``scheme:id`` in a message opens,
with ``{id}`` where the id goes::

    [links]
    tracker = "https://tracker.example.com/issue/{id}"

The desktop app reads them here and hands them to its pages, which draw a
``tracker:1234`` in a message as a link to that address (``lib/autolinks.ts``).
Mycelium knows no scheme by name. An entry is taken only when its scheme is a
plain lowercase word and its address is http or https with ``{id}`` in it; any
other entry is left out, and the app is told why. Like the widgets, the file is
read again when it changes.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import toml

from mycelium.desktop.widgets import default_path

#: The event the supervisor sends the app when the links change.
EVENT = "links"
#: What a scheme may be: a lowercase word, with digits and dashes after its first letter.
SCHEME = re.compile(r"[a-z][a-z0-9-]{0,31}")
#: Where the id goes in an address.
ID = "{id}"
#: Schemes that already mean something in a message, so a link of the same
#: name would take over an address or a memory link.
TAKEN = frozenset({"http", "https", "mailto", "myc"})

_UNREAD = object()


def read_links(raw: Any) -> tuple[dict[str, str], list[str]]:
    """The entries of a ``[links]`` table that can be used, and why each other one can't."""
    if raw is None:
        return {}, []
    if not isinstance(raw, dict):
        return {}, ["[links] has to be a table of scheme = address"]
    links: dict[str, str] = {}
    problems: list[str] = []
    for scheme, address in raw.items():
        why = _problem(scheme, address)
        if why:
            problems.append(f"{scheme}: {why}")
        else:
            links[scheme] = address
    return links, problems


def problem(scheme: str, address: Any) -> str | None:
    """Why ``scheme = address`` can't be a link, or None when it can."""
    return _problem(scheme, address)


def _problem(scheme: str, address: Any) -> str | None:
    if not SCHEME.fullmatch(scheme):
        return "a scheme is a lowercase word, like tracker"
    if scheme in TAKEN:
        return "that scheme already means something in a message"
    if not isinstance(address, str):
        return "the address has to be text"
    parts = urlsplit(address.replace(ID, "id"))
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return "only an http or https address is used"
    if ID not in address:
        return f"the address needs {ID} where the id goes"
    return None


class Links:
    """``[links]`` as the file says now, read again when it changes."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_path()
        self._mtime: Any = _UNREAD
        self.links: dict[str, str] = {}
        self.problems: list[str] = []

    def tick(self) -> bool:
        """Read the file if it has changed; ``True`` when there's news to send."""
        try:
            mtime: float | None = self.path.stat().st_mtime
        except OSError:
            mtime = None
        if mtime == self._mtime:
            return False
        # The first read is always sent, so an app that kept what an earlier
        # run of the supervisor said is told what the file says now.
        first, self._mtime = self._mtime is _UNREAD, mtime
        links: dict[str, str] = {}
        problems: list[str] = []
        if mtime is not None:
            try:
                raw = toml.loads(self.path.read_text(encoding="utf-8")).get("links")
            except Exception as e:  # noqa: BLE001 - a bad file links nothing and says why
                problems = [f"{self.path} isn't valid: {e}".splitlines()[0]]
            else:
                links, problems = read_links(raw)
        changed = (links, problems) != (self.links, self.problems)
        self.links, self.problems = links, problems
        return first or changed

    def snapshot(self) -> dict[str, Any]:
        """The event the app is sent: the usable links, and why any others were left out."""
        return {
            "type": EVENT,
            "config": str(self.path),
            "links": dict(self.links),
            "problems": list(self.problems),
        }
