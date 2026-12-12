# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The parts of a ``mycelium-render`` block that read output: the ``git-tree``
tree, a test run's summary line, and the run facts."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from mycelium.render import facts, git_tree, test_run


def _z(*fields: str) -> str:
    return "".join(f"{f}\0" for f in fields)


NAME_STATUS = _z(
    "A", "web/src/lib/view-page.ts",
    "A", "web/src/lib/view-page.test.ts",
    "A", "web/src/lib/view-page.frame.test.ts",
    "M", "web/src/lib/page-headers.ts",
    "R087", "cli/old_name.py", "cli/new_name.py",
    "A", "cli/tests/test_new_name.py",
    "M", "web/package-lock.json",
    "M", "docs/reference.html",
    "A", "assets/logo.png",
)  # fmt: skip
NUMSTAT = _z(
    "358\t0\tweb/src/lib/view-page.ts",
    "126\t0\tweb/src/lib/view-page.test.ts",
    "294\t0\tweb/src/lib/view-page.frame.test.ts",
    "5\t3\tweb/src/lib/page-headers.ts",
    "4\t2\t", "cli/old_name.py", "cli/new_name.py",
    "40\t0\tcli/tests/test_new_name.py",
    "1902\t47\tweb/package-lock.json",
    "131\t0\tdocs/reference.html",
    "-\t-\tassets/logo.png",
)  # fmt: skip


@pytest.fixture
def tree() -> dict:
    return git_tree.tree_of(NAME_STATUS, NUMSTAT, generated=frozenset({"docs/reference.html"}))


def test_files_group_by_folder_with_their_counts(tree) -> None:
    dirs = [g["dir"] for g in tree["groups"]]
    assert dirs == ["assets/", "cli/", "web/src/lib/"]
    web = {r["name"]: r for r in tree["groups"][2]["files"]}
    assert (web["page-headers.ts"]["status"], web["page-headers.ts"]["added"]) == ("modified", 5)
    assert web["view-page.ts"]["status"] == "added"


def test_a_test_sits_under_the_file_it_tests(tree) -> None:
    web = {r["name"]: r for r in tree["groups"][2]["files"]}
    assert [t["name"] for t in web["view-page.ts"]["tests"]] == [
        "view-page.test.ts",
        "view-page.frame.test.ts",
    ]
    assert "view-page.test.ts" not in web
    # In a tests/ folder elsewhere, found by name.
    cli = tree["groups"][1]["files"]
    assert [r["name"] for r in cli] == ["new_name.py"]
    assert cli[0]["tests"][0]["path"] == "cli/tests/test_new_name.py"


def test_a_rename_says_where_it_came_from(tree) -> None:
    moved = tree["groups"][1]["files"][0]
    assert (moved["status"], moved["from"], moved["added"], moved["deleted"]) == (
        "renamed",
        "cli/old_name.py",
        4,
        2,
    )


def test_lockfiles_and_generated_files_fold_with_their_counts(tree) -> None:
    folded = tree["folded"]
    assert [f["path"] for f in folded["lockfiles"]["files"]] == ["web/package-lock.json"]
    assert (folded["lockfiles"]["added"], folded["lockfiles"]["deleted"]) == (1902, 47)
    assert [f["path"] for f in folded["generated"]["files"]] == ["docs/reference.html"]
    shown = [r["path"] for g in tree["groups"] for r in g["files"]]
    assert "web/package-lock.json" not in shown
    assert tree["totals"] == {"files": 9, "added": 2860, "deleted": 52}


def test_a_binary_file_has_no_line_counts(tree) -> None:
    logo = tree["groups"][0]["files"][0]
    assert (logo["added"], logo["deleted"]) == (None, None)


def test_the_plain_text_reads_as_the_tree(tree) -> None:
    text = git_tree.text_of(tree)
    assert (
        "web/src/lib/\n  page-headers.ts  +5 -3\n  view-page.ts  +358  new\n    view-page.test.ts  +126"
        in text
    )
    assert "logo.png  binary  new" in text
    assert "folded: lockfiles 1 file +1902 -47 · generated 1 file +131 -0" in text
    assert text.endswith("9 files changed, +2860 -52")


@pytest.mark.parametrize(
    ("path", "stem"),
    [
        ("a/view-page.test.ts", "view-page"),
        ("a/view-page.frame.test.ts", "view-page"),
        ("a/Button.spec.tsx", "Button"),
        ("tests/test_rooms.py", "rooms"),
        ("pkg/rooms_test.go", "rooms"),
        ("a/view-page.ts", None),
        ("a/testing.py", None),
    ],
)
def test_what_counts_as_a_test(path: str, stem: str | None) -> None:
    assert git_tree.test_stem(path) == stem


@pytest.mark.parametrize(
    ("output", "summary"),
    [
        ("..........\n===== 526 passed in 41.2s =====\n", "526 passed in 41.2s"),
        ("x\n= 2 failed, 524 passed in 40.0s =\n", "2 failed, 524 passed in 40.0s"),
        (
            " Test Files  247 passed (247)\n      Tests  2577 passed (2577)\n   Duration  9s\n",
            "Tests  2577 passed (2577)",
        ),
        ("ok  \tgithub.com/x/y\t0.4s\n", "ok  \tgithub.com/x/y\t0.4s"),
        ("test result: ok. 12 passed; 0 failed\n", "test result: ok. 12 passed; 0 failed"),
        ("\x1b[32m3 passed\x1b[0m\n", "3 passed"),
        ("compiling\ndone, nothing matched\n", "done, nothing matched"),
        ("", ""),
    ],
)
def test_the_summary_line_is_the_runners_own(output: str, summary: str) -> None:
    assert test_run.summary_of(output) == summary


def _repo(tmp_path: Path) -> Path:
    def run(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    run("init", "-q", "-b", "main")
    run("config", "user.email", "agent@example.com")
    run("config", "user.name", "Agent")
    (tmp_path / "app.py").write_text("x = 1\n")
    run("add", ".")
    run("commit", "-qm", "first")
    return tmp_path


def test_the_facts_say_where_it_ran(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    clean = facts.run_facts(repo, "builder")
    assert clean["branch"] == "main"
    assert len(clean["head"]) == 40
    assert clean["uncommitted"] is False
    assert clean["handle"] == "builder"
    (repo / "app.py").write_text("x = 2\n")
    assert facts.run_facts(repo, "builder")["uncommitted"] is True


def test_the_facts_outside_a_checkout_say_nothing_false(tmp_path: Path) -> None:
    out = facts.run_facts(tmp_path, "builder")
    assert (out["branch"], out["head"], out["uncommitted"]) == (None, None, None)
