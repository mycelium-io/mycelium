# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium desktop link``: saving a ``[links]`` entry, as the desktop app does
when someone uses the address a message's context brought."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from typer.testing import CliRunner

from mycelium.cli import app
from mycelium.config import MyceliumConfig
from mycelium.desktop.links import read_links

if TYPE_CHECKING:
    from pathlib import Path

runner = CliRunner()


def test_it_saves_an_entry_the_app_reads_and_keeps_the_others(isolated_home: Path):
    first = runner.invoke(app, ["desktop", "link", "tracker", "https://tracker.example/issue/{id}"])
    assert first.exit_code == 0
    result = runner.invoke(app, ["desktop", "link", "geumul", "https://geumul.example/scene/{id}"])
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {
        "scheme": "geumul",
        "address": "https://geumul.example/scene/{id}",
    }
    links, problems = read_links(MyceliumConfig.load().links)
    assert links == {
        "tracker": "https://tracker.example/issue/{id}",
        "geumul": "https://geumul.example/scene/{id}",
    }
    assert problems == []


def test_an_entry_the_app_would_leave_out_isnt_saved(isolated_home: Path):
    for scheme, address in [
        ("geumul", "javascript:alert(1)/{id}"),
        ("geumul", "https://geumul.example/scene"),
        ("Geumul", "https://geumul.example/{id}"),
        ("https", "https://geumul.example/{id}"),
    ]:
        result = runner.invoke(app, ["desktop", "link", scheme, address])
        assert result.exit_code == 2
    assert not MyceliumConfig.load().links
