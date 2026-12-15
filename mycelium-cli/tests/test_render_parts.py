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


def _by_path(tree: dict) -> dict[str, dict]:
    return {r["path"]: r for r in tree["files"]}


def test_each_file_has_its_status_and_counts(tree) -> None:
    files = _by_path(tree)
    headers = files["web/src/lib/page-headers.ts"]
    assert (headers["status"], headers["added"], headers["deleted"]) == ("modified", 5, 3)
    assert files["web/src/lib/view-page.ts"]["status"] == "added"
    assert list(files) == sorted(files), "in path order"


def test_a_test_names_the_file_it_tests(tree) -> None:
    files = _by_path(tree)
    assert files["web/src/lib/view-page.test.ts"]["test_of"] == "web/src/lib/view-page.ts"
    assert files["web/src/lib/view-page.frame.test.ts"]["test_of"] == "web/src/lib/view-page.ts"
    # In a tests/ folder elsewhere, found by name.
    assert files["cli/tests/test_new_name.py"]["test_of"] == "cli/new_name.py"
    assert files["web/src/lib/view-page.ts"]["test_of"] is None


def _placed(*paths: str) -> dict[str, str | None]:
    """Which source each test in ``paths`` is put under."""
    names = _z(*(x for p in paths for x in ("A", p)))
    counts = _z(*(f"1\t0\t{p}" for p in paths))
    tree = git_tree.tree_of(names, counts)
    return {r["path"]: r["test_of"] for r in tree["files"] if git_tree.test_stem(r["path"])}


def test_when_two_sources_share_a_name_the_closest_folder_wins() -> None:
    placed = _placed(
        "api/app/routes/fields.py",
        "api/app/services/fields.py",
        "api/tests/services/test_fields.py",
    )
    assert placed == {"api/tests/services/test_fields.py": "api/app/services/fields.py"}


def test_when_two_sources_are_equally_close_the_test_stands_alone() -> None:
    placed = _placed(
        "api/app/routes/fields.py", "api/app/services/fields.py", "api/tests/test_fields.py"
    )
    assert placed == {"api/tests/test_fields.py": None}


def test_a_test_beside_its_source_wins_over_one_elsewhere() -> None:
    placed = _placed("web/a/b/x.ts", "web/c/b/x.ts", "web/a/b/x.test.ts")
    assert placed == {"web/a/b/x.test.ts": "web/a/b/x.ts"}


def test_a_rename_says_where_it_came_from(tree) -> None:
    moved = _by_path(tree)["cli/new_name.py"]
    assert (moved["status"], moved["from"], moved["added"], moved["deleted"]) == (
        "renamed",
        "cli/old_name.py",
        4,
        2,
    )
    assert "from" not in _by_path(tree)["web/src/lib/view-page.ts"]


def test_lockfiles_and_generated_files_fold_with_their_counts(tree) -> None:
    assert tree["folded"] == [
        {"label": "lockfiles", "files": ["web/package-lock.json"], "added": 1902, "deleted": 47},
        {"label": "generated", "files": ["docs/reference.html"], "added": 131, "deleted": 0},
    ]
    assert "web/package-lock.json" not in _by_path(tree)
    assert tree["totals"] == {"files": 9, "added": 2860, "deleted": 52}


def test_a_binary_file_has_no_line_counts(tree) -> None:
    logo = _by_path(tree)["assets/logo.png"]
    assert (logo["added"], logo["deleted"]) == (None, None)


def test_the_plain_text_reads_as_the_tree(tree) -> None:
    text = git_tree.text_of(tree)
    assert (
        "web/src/lib/\n  page-headers.ts  +5 -3\n  view-page.ts  +358  new\n"
        "    view-page.frame.test.ts  +294  new\n    view-page.test.ts  +126  new\n" in text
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
        # A module named like a test, outside a tests folder, is no test.
        ("src/mycelium/render/test_run.py", None),
        ("pkg/tests/sub/rooms_test.py", "rooms"),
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
    assert clean["dirty"] is False
    assert clean["handle"] == "builder"
    (repo / "app.py").write_text("x = 2\n")
    assert facts.run_facts(repo, "builder")["dirty"] is True


def test_the_facts_outside_a_checkout_say_nothing_false(tmp_path: Path) -> None:
    out = facts.run_facts(tmp_path, "builder")
    assert (out["branch"], out["head"], out["dirty"], out["repo"]) == (None, None, None, None)


@pytest.mark.parametrize(
    ("remote", "repo"),
    [
        ("https://github.com/mycelium-io/mycelium.git", "mycelium-io/mycelium"),
        ("https://github.com/mycelium-io/mycelium", "mycelium-io/mycelium"),
        ("https://github.com/mycelium-io/mycelium/", "mycelium-io/mycelium"),
        ("git@github.com:mycelium-io/mycelium.git", "mycelium-io/mycelium"),
        ("ssh://git@github.com/mycelium-io/mycelium.git", "mycelium-io/mycelium"),
        ("ssh://git@github.com:22/acme/shop.js", "acme/shop.js"),
        # Credentials in the URL are read past and never kept.
        ("https://x-access-token:ghs_secret123@github.com/acme/shop.git", "acme/shop"),
        ("https://agent@github.com/acme/shop", "acme/shop"),
        # Not GitHub, or not a repository on it.
        ("https://gitlab.com/acme/shop.git", None),
        ("git@bitbucket.org:acme/shop.git", None),
        ("https://github.com.evil.example/acme/shop.git", None),
        ("https://github.com/acme", None),
        ("https://github.com/acme/...git", None),
        ("git@github.com:acme/..", None),
        ("https://github.com/acme/.dotfiles", "acme/.dotfiles"),
        ("/srv/git/shop.git", None),
        ("", None),
        (None, None),
    ],
)
def test_the_repo_is_a_github_remote_s_owner_and_name(remote: str | None, repo: str | None) -> None:
    assert facts.github_repo(remote) == repo


def test_the_facts_name_the_checkout_s_github_repo_and_never_its_url(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    assert facts.run_facts(repo, "builder")["repo"] is None, "no remote"
    subprocess.run(
        [
            "git",
            "remote",
            "add",
            "origin",
            "https://x-access-token:ghs_secret123@github.com/acme/shop.git",
        ],
        cwd=repo,
        check=True,
    )
    got = facts.run_facts(repo, "builder")
    assert got["repo"] == "acme/shop"
    assert "ghs_secret123" not in repr(got)
    subprocess.run(
        ["git", "remote", "set-url", "origin", "https://gitlab.com/acme/shop.git"],
        cwd=repo,
        check=True,
    )
    assert facts.run_facts(repo, "builder")["repo"] is None
