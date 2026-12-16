# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The markdown and the links in it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rich.console import Console

from mycelium import mentions
from mycelium.tui.render.markdown import CODE_FOLD, Context, render
from mycelium.tui.render.palette import DARK
from mycelium.tui.state.message_links.find import links
from mycelium.tui.state.message_links.shapes import Kind
from mycelium.tui.state.model import short_id

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "mentions.json").read_text()
)


def plain(text: str, *, open_: bool = False, threads=None) -> str:  # noqa: ANN001
    console = Console(width=60, color_system=None, record=True)
    console.print(render(text, Context(DARK, threads or {}, open=open_)))
    return "\n".join(line.rstrip() for line in console.export_text().splitlines())


@pytest.mark.parametrize(
    # Code is set apart by the markdown before tokens are looked for.
    "case",
    [c for c in CONTRACT["cases"] if "`" not in c["text"] and "~~~" not in c["text"]],
    ids=lambda c: c["text"][:40],
)
def test_mention_spans_are_the_contracts_mentions(case: dict) -> None:
    found = [s.text for s in links(case["text"]) if s.kind is Kind.MENTION]
    named = [
        {"handle": said.lstrip("@!~"), "mode": mentions.MODES[said[1:2] if said[1] in "!~" else ""]}
        for said in found
        if said.lstrip("@!~").lower() not in mentions.GROUPS
    ]
    assert named == mentions.mentions(case["text"])


def test_links_embeds_and_skills_are_chips_and_a_directive_is_hidden() -> None:
    drawn = plain("see [[decisions/x|the call]] ![[spec]] /deploy [[mycelium: stance=accept]]")
    assert drawn == "see  the call   ↳ spec   /deploy"


def test_a_thread_id_says_which_thread() -> None:
    episode = "urn:mycelium:episode:acme:e7a1c3d9"
    assert short_id(episode) == "e7a1c3d9"
    assert "e7a1c3d9 ↗ Alerts" in plain("see e7a1c3d9", threads={"e7a1c3d9": (episode, "Alerts")})
    assert "↗" not in plain("a deadbeef01 hash")
    assert "↗" not in plain("not ours e7a1c3d9")


def test_blocks() -> None:
    text = "# Title\n\n- one\n  - two\n- [x] done\n\n> quoted\n\n1. a\n2. b\n\n---"
    drawn = plain(text)
    for expected in ("Title", "━━━━━", "• one", "◦ two", "☑ done", "│ quoted", "1. a", "──"):
        assert expected in drawn


def test_a_table_keeps_its_cells() -> None:
    drawn = plain("| a | b |\n|---|--:|\n| 1 | 22 |")
    assert "│ a │" in drawn and "22 │" in drawn


def test_long_code_folds_until_the_message_is_open() -> None:
    code = "```py\n" + "\n".join(f"x = {i}" for i in range(10)) + "\n```"
    assert f"{10 - CODE_FOLD + 1} more lines" in plain(code)
    assert "x = 9" in plain(code, open_=True)
