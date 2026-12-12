# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A ``git-diff``, a ``git-show`` and a ``git-log``, read and drawn."""

from __future__ import annotations

import copy
from typing import Any

from mycelium.tui.data.blocks import frozen
from mycelium.tui.render.palette import DARK
from mycelium.tui.state.blocks.diff import Diff, LineKind
from mycelium.tui.state.blocks.model import Excerpt, Log
from tests.tui.blocks.helpers import (
    DIFF,
    LIB,
    LOG,
    LOG_FAILED,
    SHOW,
    color_of,
    fence,
    plain,
    styled,
)

HEADERS = f"{LIB}/page-headers.ts"
FRAME = 'headers.set("X-Frame-Options", "DENY");'
NO_STORE = 'headers.set("Cache-Control", "no-store");'


def with_more(entry: dict[str, Any]) -> dict[str, Any]:
    """The contract's diff with a binary file and a folded lockfile too."""
    out = copy.deepcopy(entry)
    out["data"]["files"].append(
        {"path": "docs/logo.png", "status": "added", "added": None, "deleted": None, "hunks": []}
    )
    out["data"]["folded"] = [
        {"label": "lockfiles", "files": ["pnpm-lock.yaml"], "added": 40, "deleted": 2}
    ]
    out["data"]["totals"] = {"files": 3, "added": 42, "deleted": 3}
    return out


def test_a_diff_is_read_with_its_hunks() -> None:
    (block,) = frozen.blocks({frozen.KEY: [with_more(DIFF)]})
    assert isinstance(block.drawn, Diff)
    page, logo = block.drawn.files
    kinds = [n.kind for n in page.hunks[0].lines]
    assert kinds == [
        LineKind.CONTEXT,
        LineKind.REMOVED,
        LineKind.ADDED,
        LineKind.ADDED,
        LineKind.CONTEXT,
    ]
    # A removed line goes by its old number, any other by its new one.
    assert [n.number for n in page.hunks[0].lines] == [12, 13, 13, 14, 15]
    assert logo.added is None
    assert [f.label for f in block.drawn.folded] == ["lockfiles"]


def test_a_folded_diff_shows_its_files_and_how_much_is_kept_back() -> None:
    entry = with_more(DIFF)
    out = plain(fence(DIFF["source"]), [entry])
    page = next(line for line in out.splitlines() if line.lstrip().startswith(HEADERS))
    logo = next(line for line in out.splitlines() if "docs/logo.png" in line)
    assert "changed" in page
    assert page.endswith("+2 −1")
    assert logo.endswith("new  binary")
    assert FRAME not in out
    assert "⋯ 6 lines folded" in out
    assert "folded: lockfiles 1 file +40 −2" in out
    assert "3 files changed +42 −3" in out


def test_an_unfolded_diff_shows_every_line_by_its_number() -> None:
    key = DIFF["source"]
    drawing = styled(fence(key), [DIFF], unfolded=frozenset({key}))
    out = drawing.plain
    assert DIFF["data"]["files"][0]["hunks"][0]["header"] in out
    assert f"13 −   {NO_STORE}" in out
    assert f"14 +   {FRAME}" in out
    assert "15     return headers;" in out
    assert "lines folded" not in out
    assert color_of(drawing, "X-Frame-Options") == DARK.green
    assert color_of(drawing, '"no-store"') == DARK.red


def test_a_rename_says_where_the_file_was() -> None:
    entry = copy.deepcopy(DIFF)
    entry["data"]["files"][0] |= {"status": "renamed", "from": f"{LIB}/headers.ts"}
    assert f"from {LIB}/headers.ts" in plain(fence(DIFF["source"]), [entry])


def test_an_excerpt_has_its_real_line_numbers_and_where_its_from() -> None:
    (block,) = frozen.blocks({frozen.KEY: [SHOW]})
    assert isinstance(block.drawn, Excerpt)
    assert block.drawn.file_lines == SHOW["data"]["file_lines"]
    out = plain(fence(SHOW["source"]), [SHOW])
    assert f"{LIB}/view-page.ts at d9bc967 · lines 40–43 of 358" in out
    assert "40  export function viewPage(html: string): string {" in out
    assert "41    const body = sanitize(html);" in out


def test_an_excerpt_of_one_line_says_so() -> None:
    entry = copy.deepcopy(SHOW)
    entry["data"]["lines"] = entry["data"]["lines"][1:2]
    entry["data"]["file_lines"] = None
    assert f"{LIB}/view-page.ts at d9bc967 · line 41\n" in plain(fence(SHOW["source"]), [entry])


def test_a_log_is_a_commit_to_a_row_by_its_handle_or_its_author() -> None:
    (block,) = frozen.blocks({frozen.KEY: [LOG]})
    assert isinstance(block.drawn, Log)
    lines = plain(fence(LOG["source"]), [LOG]).splitlines()
    first = next(line for line in lines if line.lstrip().startswith("d9bc967"))
    second = next(line for line in lines if line.lstrip().startswith("904c6c1"))
    assert "Draw a page in a sandboxed frame" in first
    assert first.rstrip().endswith("@builder")
    # No trailer, so the git name; never the trailer's author shown as a handle.
    assert second.rstrip().endswith("Avery Chen")
    assert "more commit" not in "\n".join(lines)


def test_a_log_says_how_many_commits_it_left_out_and_how_old_each_is() -> None:
    entry = copy.deepcopy(LOG)
    entry["data"]["total"] = 5
    entry["data"]["commits"][0]["at"] = "2026-12-12T09:30:00+00:00"
    out = plain(fence(LOG["source"]), [entry], width=48)
    assert "3 more commits" in out
    first = next(line for line in out.splitlines() if line.lstrip().startswith("d9bc967"))
    # Who made it stays whole; the subject is what's cut.
    assert first.rstrip().endswith("@builder · 2h")
    assert "…" in first


def test_a_git_type_that_couldnt_run_is_drawn_as_its_error() -> None:
    (block,) = frozen.blocks({frozen.KEY: [LOG_FAILED]})
    assert block.drawn is None
    out = plain(fence(LOG_FAILED["source"]), [LOG_FAILED], width=200)
    assert "fatal: ambiguous argument 'main..no-such-branch'" in out
    assert "exit 128" in out


def test_one_with_data_but_nothing_to_draw_is_drawn_as_its_text() -> None:
    entry = {**LOG, "data": {}}
    (block,) = frozen.blocks({frozen.KEY: [entry]})
    assert block.drawn is None
    assert "Add the page headers  Avery Chen" in plain(fence(LOG["source"]), [entry])


def test_where_an_excerpt_is_from_breaks_between_its_facts() -> None:
    out = plain(fence(SHOW["source"]), [SHOW], width=56).splitlines()
    at = next(i for i, line in enumerate(out) if "view-page.ts at d9bc967" in line)
    assert out[at + 1].strip() == "lines 40–43 of 358"
