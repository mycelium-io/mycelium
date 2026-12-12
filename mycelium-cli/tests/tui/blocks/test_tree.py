# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A ``git-tree`` laid out and drawn: files under their folder, tests under
their source, columns that line up, and a bar that gives way to names."""

from __future__ import annotations

import copy

from mycelium.tui.render.blocks import files
from mycelium.tui.state.blocks.tree import FileStatus, RowKind, Tree, TreeFile, tree_rows
from tests.tui.blocks.helpers import LIB, TREE, fence, plain


def file(path: str, test_of: str | None = None) -> TreeFile:
    return TreeFile(path, FileStatus.ADDED, 1, 0, test_of)


def test_files_sit_under_their_folder_and_tests_under_their_source() -> None:
    rows = tree_rows(
        Tree(
            (
                file("src/b.py"),
                file("src/b_test.py", test_of="src/b.py"),
                file("tests/test_a.py", test_of="src/a.py"),
                file("src/a.py"),
                file("README.md"),
            )
        )
    )
    assert [(r.depth, r.name, r.kind) for r in rows] == [
        (0, "README.md", RowKind.FILE),
        (0, "src/", RowKind.FOLDER),
        (1, "a.py", RowKind.FILE),
        # A test in another folder says where it is.
        (2, "tests/test_a.py", RowKind.TEST),
        (1, "b.py", RowKind.FILE),
        (2, "b_test.py", RowKind.TEST),
    ]


def test_a_test_whose_source_didnt_change_is_a_file_of_its_folder() -> None:
    rows = tree_rows(Tree((file("tests/test_a.py", test_of="src/a.py"),)))
    assert [(r.name, r.kind) for r in rows] == [
        ("tests/", RowKind.FOLDER),
        ("test_a.py", RowKind.FILE),
    ]


def test_counts_say_what_kind_of_change() -> None:
    assert files.count(TreeFile("a", FileStatus.ADDED, 358, 0)) == "358"
    assert files.count(TreeFile("a", FileStatus.DELETED, 0, 40)) == "−40"
    assert files.count(TreeFile("a", FileStatus.MODIFIED, 5, 3)) == "+5 −3"
    assert files.count(TreeFile("a", FileStatus.RENAMED, 0, 0)) == ""
    assert files.count(TreeFile("a", FileStatus.ADDED, None, None)) == "binary"


def test_a_bar_is_sized_against_the_heaviest_file() -> None:
    assert files.bar(TreeFile("a", FileStatus.ADDED, 358, 0), 358) == files.BAR
    assert files.bar(TreeFile("a", FileStatus.ADDED, 179, 0), 358) == files.BAR // 2
    # Lines removed weigh as much as lines added.
    assert files.bar(TreeFile("a", FileStatus.DELETED, 0, 179), 358) == files.BAR // 2
    # Any change shows, however small.
    assert files.bar(TreeFile("a", FileStatus.MODIFIED, 1, 0), 358) == 1
    assert files.bar(TreeFile("a", FileStatus.RENAMED, 0, 0), 358) == 0
    assert files.bar(TreeFile("a", FileStatus.ADDED, None, None), 358) == 0


def test_a_git_tree_is_drawn_in_place_of_its_fence() -> None:
    out = plain("Review.\n\n" + fence(TREE["source"]), [TREE])
    assert "range: 904c6c1" not in out
    lines = out.splitlines()
    caption = next(line for line in lines if "$ git diff" in line)
    assert caption.endswith("git-tree")
    page = next(line for line in lines if "view-page.ts" in line)
    test = next(line for line in lines if "view-page.test.ts" in line)
    # The test is indented under its source, and the columns line up.
    assert test.index("view-page") > page.index("view-page")
    assert page.index("new") == test.index("new")
    assert page.rstrip().endswith("━" * files.BAR)
    assert "folded: lockfiles 1 file +1902 −47 · 5 files changed +2395 −52" in out
    assert "as of d9bc967 · pages/view · @builder · 2h" in out


def test_a_narrow_tree_drops_the_bar_and_cuts_folders_from_the_left() -> None:
    assert "━" not in plain(fence(TREE["source"]), [TREE], width=44)
    out = plain(fence(TREE["source"]), [TREE], width=24)
    assert "…/src/lib/" in out
    assert "mycelium-frontend/src/lib/" not in out


def test_the_bar_goes_before_any_name_is_cut() -> None:
    entry = copy.deepcopy(TREE)
    entry["data"]["files"][1]["path"] = f"{LIB}/a-name-long-enough-to-need-the-room.ts"
    out = plain(fence(TREE["source"]), [entry], width=64)
    assert "a-name-long-enough-to-need-the-room.ts" in out
    assert "━" not in out
    assert "━" in plain(fence(TREE["source"]), [TREE], width=64)
