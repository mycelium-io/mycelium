# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium-render`` blocks, run once on ``memory set`` and frozen beside the
text, against ``contracts/render-blocks.json``.

The types run for real here, in a git repository made for the test, so what
is frozen is what git and a test command really say.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from mycelium.render import blocks, git_diff, git_log, git_show, git_tree, run, test_run
from tests.conftest import install_stand_in_hub, memory_read

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "render-blocks.json").read_text(
        encoding="utf-8"
    )
)


def _fence(name: str, body: str) -> str:
    return f"```{name}\n{body}\n```"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
    return done.stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A checkout with two commits: an app file and its test, then a change,
    a lockfile and a commit carrying a Mycelium-Handle trailer."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "agent@example.com")
    _git(tmp_path, "config", "user.name", "Mycelium Agent")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "pay.py").write_text("def pay():\n    return 1\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "Start")
    _git(tmp_path, "tag", "start")
    (tmp_path / "src" / "pay.py").write_text(
        "def pay():\n    return 2\n\n\ndef refund():\n    return -2\n"
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_pay.py").write_text("def test_pay():\n    assert True\n")
    (tmp_path / "uv.lock").write_text("lock\n" * 30)
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-qm", "Add refunds\n\nMycelium-Handle: builder")
    return tmp_path


def _render(markdown: str, cwd: Path) -> list[run.Rendered]:
    return run.render(run.check_blocks(markdown), cwd, "builder")


# ── the contract ───────────────────────────────────────────────────────────────


def test_every_link_a_reader_builds_is_a_github_url_from_the_repo() -> None:
    known = {"repo", "head", "branch", "sha", "path", "line", "base", "tip"}
    links = {
        k: v for k, v in CONTRACT["links"].items() if not k.startswith("_") and k != "examples"
    }
    assert set(links) == {"commit", "file", "file_line", "range", "branch"}
    for template in links.values():
        assert template.startswith("https://github.com/{repo}/")
        assert set(re.findall(r"{(\w+)}", template)) <= known


#: The fields the contract says are percent-encoded a segment at a time.
_ENCODED = {"path", "branch", "base", "tip"}


def _link(example: dict) -> str:
    """A link built as the contract says: its template filled in, each encoded
    field percent-encoded one segment at a time, keeping the `/`. A test-run's
    path is its `dir` joined with the path its output names."""
    from urllib.parse import quote

    filled = dict(example)
    if filled.get("dir"):
        filled["path"] = f"{filled['dir']}/{filled['path']}"

    def fill(m: re.Match[str]) -> str:
        value = str(filled[m.group(1)])
        if m.group(1) in _ENCODED:
            return "/".join(quote(part, safe="") for part in value.split("/"))
        return value

    return re.sub(r"{(\w+)}", fill, CONTRACT["links"][example["link"]])


@pytest.mark.parametrize("example", CONTRACT["links"]["examples"], ids=lambda e: e["url"][-24:])
def test_each_link_example_is_what_the_rule_builds(example: dict) -> None:
    assert _link(example) == example["url"]


def test_the_link_examples_cover_every_template_and_the_awkward_characters() -> None:
    examples = CONTRACT["links"]["examples"]
    assert {e["link"] for e in examples} == {"commit", "file", "file_line", "range", "branch"}
    filled = " ".join(str(e.get(f, "")) for e in examples for f in _ENCODED)
    assert all(c in filled for c in " #?")


def test_the_names_are_the_contracts() -> None:
    assert CONTRACT["fence"] == blocks.RENDER_FENCE
    assert CONTRACT["key"] == blocks.FROZEN_KEY
    assert list(CONTRACT["types"]) == list(run.TYPES)
    interactive = CONTRACT["interactive"]
    assert interactive["key"] == blocks.ACTIONS_KEY
    assert tuple(interactive["types"]) == blocks.INTERACTIVE
    assert not set(blocks.INTERACTIVE) & set(run.TYPES), "an interactive type never runs"


def test_every_type_has_an_example_and_a_failure_where_one_can_fail() -> None:
    examples = CONTRACT["examples"]
    assert {e["type"] for e in examples} == set(run.TYPES)
    assert any(e["type"] == "test-run" and e["facts"]["exit_code"] for e in examples)
    assert any(e["type"].startswith("git-") and e["data"] is None for e in examples)
    for e in examples:
        assert list(e) == CONTRACT["entry_fields"]
        assert list(e["facts"]) == CONTRACT["fact_fields"]
        assert "\t" not in e["text"]
        assert "\x1b" not in e["text"]


_TEXT_OF = {
    "git-tree": lambda e: git_tree.text_of(e["data"]),
    "git-diff": lambda e: git_diff.text_of(e["data"]),
    "git-show": lambda e: git_show.text_of(e["data"]),
    "git-log": lambda e: git_log.text_of(e["data"]),
    "test-run": lambda e: test_run.text_of(e["command"], e["data"], e["facts"]["exit_code"]),
}


@pytest.mark.parametrize("example", CONTRACT["examples"], ids=lambda e: e["type"])
def test_each_examples_text_is_what_the_cli_makes_from_its_data(example: dict) -> None:
    if example["data"] is not None:
        assert _TEXT_OF[example["type"]](example) == example["text"]
    found = blocks.find_blocks(_fence(blocks.RENDER_FENCE, example["source"]))
    assert [b.kind for b in found] == [example["type"]]
    assert found[0].source == example["source"]


@pytest.mark.parametrize(
    "example", CONTRACT["interactive"]["examples"], ids=lambda e: e["source"].split("\n")[0]
)
def test_each_interactive_example_is_a_block_the_save_accepts(example: dict) -> None:
    (found,) = blocks.find_blocks(_fence(blocks.RENDER_FENCE, example["source"]))
    assert found.interactive
    blocks.check_interactive(found)
    assert run.render([found], Path.cwd(), "builder") == [], "nothing runs for it"
    state = example["state"]
    assert state["source"] == found.source
    (what,) = set(state) - {"source"}
    assert list(state[what]) == CONTRACT["interactive"]["state_fields"][what]


# ── finding blocks ─────────────────────────────────────────────────────────────


def test_blocks_are_found_in_order_with_their_source_as_written() -> None:
    markdown = "\n\n".join(
        [
            "# Review",
            _fence("python", "type: git-tree\nrange: a..b"),  # not one of ours
            _fence(blocks.RENDER_FENCE, "type: git-tree\nrange:  main..HEAD "),
            "````md\n" + _fence(blocks.RENDER_FENCE, "type: git-log\nrange: x") + "\n````",
            _fence(blocks.RENDER_FENCE, "type: check\nfor: julia\nIt reads right."),
            _fence(blocks.RENDER_FENCE, "type: check\nfor: julia\ntext: So does this."),
        ]
    )
    found = blocks.find_blocks(markdown)
    assert [b.kind for b in found] == ["git-tree", "check", "check"]
    assert found[0].source == "type: git-tree\nrange:  main..HEAD "
    assert found[0].fields == {"type": "git-tree", "range": "main..HEAD"}
    # A check's text is its `text:` field, or the lines after its fields.
    assert [found[1].text, found[2].text] == ["It reads right.", "So does this."]


@pytest.mark.parametrize(
    ("markdown", "said"),
    [
        (_fence(blocks.RENDER_FENCE, "range: a..b"), "has no `type:`"),
        (_fence(blocks.RENDER_FENCE, "type: shell\nrun: ls"), "`type: shell`"),
        (_fence(blocks.RENDER_FENCE, "type: git-log"), "needs `range:`"),
        (_fence(blocks.RENDER_FENCE, "type: check\nIt reads right."), "needs `for:`"),
        (_fence(blocks.RENDER_FENCE, "type: check\nfor: julia"), "the thing to confirm"),
        (_fence(blocks.RENDER_FENCE, "type: follow-up\nfor: design"), "needs `title:`"),
    ],
)
def test_a_block_the_save_cant_use_is_refused_by_name(markdown: str, said: str) -> None:
    with pytest.raises(blocks.BlockError, match=r"block 1 .*") as caught:
        run.check_blocks(markdown)
    assert said in str(caught.value)


@pytest.mark.parametrize(
    "body",
    [
        "type: git-log\nrange: --output=/tmp/x",
        "type: git-diff\nrange: main\npaths: ok.py --output=/tmp/x",
        "type: git-show\nat: -c\npath: x",
    ],
)
def test_an_argument_that_could_be_an_option_is_refused(body: str, repo: Path) -> None:
    with pytest.raises(blocks.BlockError, match="can't start with '-'"):
        _render(_fence(blocks.RENDER_FENCE, body), repo)


# ── each type, for real ────────────────────────────────────────────────────────


def test_git_tree_freezes_the_files_with_tests_under_their_source(repo: Path) -> None:
    (r,) = _render(_fence(blocks.RENDER_FENCE, "type: git-tree\nrange: start..HEAD"), repo)
    e = r.entry
    assert (e["type"], e["command"]) == (
        "git-tree",
        "git diff --name-status --numstat -M start..HEAD",
    )
    files = {f["path"]: f for f in e["data"]["files"]}
    assert files["tests/test_pay.py"]["test_of"] == "src/pay.py"
    assert (files["src/pay.py"]["added"], files["src/pay.py"]["deleted"]) == (5, 1)
    assert e["data"]["folded"] == [
        {"label": "lockfiles", "files": ["uv.lock"], "added": 30, "deleted": 0}
    ]
    assert e["facts"]["exit_code"] is None
    assert e["facts"]["head"] == _git(repo, "rev-parse", "HEAD")
    assert (e["facts"]["branch"], e["facts"]["dirty"], e["facts"]["handle"]) == (
        "main",
        False,
        "builder",
    )
    assert e["text"].endswith("3 files changed, +37 -1")


def test_git_diff_freezes_each_files_hunks_with_real_line_numbers(repo: Path) -> None:
    body = "type: git-diff\nrange: start..HEAD\npaths: src/pay.py"
    (r,) = _render(_fence(blocks.RENDER_FENCE, body), repo)
    (pay,) = r.entry["data"]["files"]
    lines = pay["hunks"][0]["lines"]
    assert {"kind": "del", "old": 2, "new": None, "text": "    return 1"} in lines
    assert {"kind": "add", "old": None, "new": 2, "text": "    return 2"} in lines
    assert {"kind": "add", "old": None, "new": 6, "text": "    return -2"} in lines
    assert r.entry["command"] == "git diff -M start..HEAD -- src/pay.py"
    assert "+def refund():" in r.entry["text"]


def test_paths_read_from_the_top_of_the_checkout_wherever_it_saves(repo: Path) -> None:
    body = "type: git-diff\nrange: start..HEAD\npaths: src/pay.py"
    (r,) = _render(_fence(blocks.RENDER_FENCE, body), repo / "tests")
    assert [f["path"] for f in r.entry["data"]["files"]] == ["src/pay.py"]


def test_git_show_freezes_the_lines_asked_for_with_their_numbers(repo: Path) -> None:
    body = "type: git-show\nat: HEAD\npath: src/pay.py\nlines: 5-6"
    (r,) = _render(_fence(blocks.RENDER_FENCE, body), repo)
    data = r.entry["data"]
    assert data["lines"] == [{"n": 5, "text": "def refund():"}, {"n": 6, "text": "    return -2"}]
    assert data["at"] == _git(repo, "rev-parse", "HEAD")
    assert data["file_lines"] == 6


def test_git_log_names_the_handle_from_the_trailer_else_the_author(repo: Path) -> None:
    (r,) = _render(_fence(blocks.RENDER_FENCE, "type: git-log\nrange: HEAD~1..HEAD"), repo)
    (commit,) = r.entry["data"]["commits"]
    assert (commit["subject"], commit["handle"], commit["author"]) == (
        "Add refunds",
        "builder",
        "Mycelium Agent",
    )
    assert commit["at"] == _git(repo, "log", "-1", "--format=%aI", "HEAD")
    (start,) = _render(_fence(blocks.RENDER_FENCE, "type: git-log\nrange: start"), repo)
    assert start.entry["data"]["commits"][0]["handle"] is None
    assert "Mycelium Agent" in start.entry["text"]


def _python(code: str) -> str:
    return f"run: {sys.executable} -c {json.dumps(code)}"


def test_test_run_freezes_the_summary_and_exit_code(repo: Path) -> None:
    body = "type: test-run\n" + _python("print('...'); print('3 passed in 0.1s')")
    (r,) = _render(_fence(blocks.RENDER_FENCE, body), repo)
    assert r.entry["data"] == {"summary": "3 passed in 0.1s", "tail": []}
    assert r.entry["facts"]["exit_code"] == 0


def test_each_block_records_the_folder_its_command_ran_in(
    repo: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """A test-run's output names files from where it ran, so the block says
    where that was, from the top of the checkout; a git type runs from the top."""
    test = _fence(blocks.RENDER_FENCE, "type: test-run\n" + _python("print('1 passed')"))
    tree = _fence(blocks.RENDER_FENCE, "type: git-tree\nrange: start")
    from_tests = _render(f"{test}\n\n{tree}", repo / "tests")
    assert [r.entry["facts"]["dir"] for r in from_tests] == ["tests", ""]
    (at_top,) = _render(test, repo)
    assert at_top.entry["facts"]["dir"] == ""
    (nowhere,) = _render(test, tmp_path_factory.mktemp("not-a-checkout"))
    assert nowhere.entry["facts"]["dir"] is None


def test_a_failing_test_run_freezes_its_exit_code_and_why(repo: Path) -> None:
    code = "import sys; print('FAILED test_pay - assert 1 == 2'); print('1 failed in 0.1s'); sys.exit(1)"
    (r,) = _render(_fence(blocks.RENDER_FENCE, "type: test-run\n" + _python(code)), repo)
    assert r.entry["facts"]["exit_code"] == 1
    assert r.entry["data"]["summary"] == "1 failed in 0.1s"
    assert "FAILED test_pay - assert 1 == 2" in r.entry["data"]["tail"]


def test_a_test_command_runs_with_no_shell(repo: Path) -> None:
    body = "type: test-run\n" + _python("import sys; print(sys.argv[1:])") + " '; touch pwned'"
    (r,) = _render(_fence(blocks.RENDER_FENCE, body), repo)
    assert not (repo / "pwned").exists()
    assert "touch pwned" in r.entry["data"]["summary"]


def test_a_command_that_isnt_there_freezes_as_not_found(repo: Path) -> None:
    (r,) = _render(_fence(blocks.RENDER_FENCE, "type: test-run\nrun: no-such-runner-xyz"), repo)
    assert r.entry["facts"]["exit_code"] == run.NOT_FOUND
    assert r.entry["data"] is None
    assert "no-such-runner-xyz: not found" in r.entry["text"]


def test_a_git_block_that_fails_freezes_with_gits_exit_code(repo: Path) -> None:
    (r,) = _render(_fence(blocks.RENDER_FENCE, "type: git-tree\nrange: main..nope"), repo)
    assert r.entry["facts"]["exit_code"] not in (None, 0)
    assert r.entry["data"] is None
    assert "nope" in r.entry["text"]


def test_the_facts_say_when_the_tree_had_uncommitted_changes(repo: Path) -> None:
    (repo / "src" / "pay.py").write_text("changed\n")
    (r,) = _render(_fence(blocks.RENDER_FENCE, "type: git-log\nrange: HEAD~1..HEAD"), repo)
    assert r.entry["facts"]["dirty"] is True


# ── the limit ──────────────────────────────────────────────────────────────────


def test_a_block_over_the_limit_stops_the_save_and_is_named(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendered = _render(
        "\n".join(
            [
                _fence(blocks.RENDER_FENCE, "type: git-log\nrange: HEAD~1..HEAD"),
                _fence(blocks.RENDER_FENCE, "type: git-diff\nrange: start..HEAD"),
            ]
        ),
        repo,
    )
    monkeypatch.setattr(run, "BLOCK_LIMIT", rendered[0].size + 1)
    with pytest.raises(blocks.BlockError, match=r"block 2 \(git-diff\) froze .* over the"):
        run.check_limits(rendered)


def test_blocks_over_the_total_stop_the_save_naming_the_largest(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rendered = _render(_fence(blocks.RENDER_FENCE, "type: git-diff\nrange: start..HEAD"), repo)
    monkeypatch.setattr(run, "TOTAL_LIMIT", rendered[0].size - 1)
    with pytest.raises(blocks.BlockError, match=r"the largest is block 1 \(git-diff\)"):
        run.check_limits(rendered)


# ── memory set ─────────────────────────────────────────────────────────────────

REVIEW = "\n\n".join(
    [
        "# Refunds review",
        "Refunds return the amount as a negative.",
        _fence(blocks.RENDER_FENCE, "type: git-tree\nrange: start..HEAD"),
        _fence(blocks.RENDER_FENCE, "type: test-run\n" + _python("print('2 passed in 0.1s')")),
        _fence(
            blocks.RENDER_FENCE,
            "type: check\nfor: julia\ntext: Refunds show as negative on the receipt.",
        ),
    ]
)


#: What the memory's last version froze, as the stand-in hub answers it;
#: empty means the memory is new.
STORED: list[dict[str, Any]] = []


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch, repo: Path):
    monkeypatch.chdir(repo)
    monkeypatch.setenv("MYCELIUM_API_URL", "http://hub")
    monkeypatch.setenv("MYCELIUM_AGENT_HANDLE", "builder")
    hub = install_stand_in_hub(monkeypatch)
    STORED.clear()

    def answer(request) -> Any:
        if request.method == "POST" and request.url.path.endswith("/memory"):
            item = json.loads(request.content)["items"][0]
            return 201, [memory_read(item["key"], room="cafe", version=1)]
        if request.method == "GET" and request.url.path.endswith("/memory/reviews/refunds"):
            if not STORED:
                return 404, {"detail": "no such memory"}
            meta = {blocks.FROZEN_KEY: STORED}
            return 200, memory_read("reviews/refunds", room="cafe", version=3, meta=meta)
        return 200, {}

    hub.answer = answer
    return hub


def _set(*args: str):
    from mycelium.cli import app

    return CliRunner().invoke(app, ["memory", "set", "reviews/refunds", "--room", "cafe", *args])


def _sent(hub) -> list[dict]:
    return [json.loads(r.content)["items"][0] for r in hub.requests if r.method == "POST"]


def test_a_review_saves_with_its_blocks_frozen_and_prints_the_digest(hub) -> None:
    result = _set("--body", REVIEW)
    assert result.exit_code == 0, result.output
    (item,) = _sent(hub)
    frozen = item["meta"][blocks.FROZEN_KEY]
    assert [e["type"] for e in frozen] == ["git-tree", "test-run"]
    assert frozen[1]["data"]["summary"] == "2 passed in 0.1s"
    assert blocks.ACTIONS_KEY not in item["meta"], "the CLI never writes a reader's actions"
    # The text is sent as written: the frozen part sits beside it.
    sent_text = item["value"]["text"] if isinstance(item["value"], dict) else item["value"]
    assert sent_text == REVIEW
    # The digest: what each block made, and the check left for a reader.
    assert "── block 1 (git-tree) ──" in result.output
    assert "2 passed in 0.1s" in result.output
    assert "── block 3 (check) ── for @julia" in result.output


def test_dry_run_shows_sizes_and_saves_nothing(hub) -> None:
    result = _set("--body", REVIEW, "--dry-run")
    assert result.exit_code == 0, result.output
    assert _sent(hub) == []
    assert "block 1 (git-tree): " in result.output
    assert "block 2 (test-run): " in result.output and "exit 0" in result.output
    assert "Nothing saved (--dry-run)." in result.output


def test_over_the_limit_the_save_errors_naming_the_block(hub, monkeypatch) -> None:
    monkeypatch.setattr(run, "BLOCK_LIMIT", 200)
    result = _set("--body", REVIEW)
    assert result.exit_code == 1
    assert "block 1 (git-tree) froze" in result.output
    assert _sent(hub) == []


def test_dry_run_over_the_limit_still_shows_every_size(hub, monkeypatch) -> None:
    monkeypatch.setattr(run, "BLOCK_LIMIT", 200)
    result = _set("--body", REVIEW, "--dry-run")
    assert result.exit_code == 1
    assert "block 1 (git-tree): " in result.output and ", over the limit" in result.output
    assert "block 2 (test-run): " in result.output
    assert "block 1 (git-tree) froze" in result.output
    assert _sent(hub) == []


def test_a_failing_command_still_saves_with_its_exit_code(hub) -> None:
    body = _fence(blocks.RENDER_FENCE, "type: test-run\n" + _python("import sys; sys.exit(3)"))
    result = _set("--body", body)
    assert result.exit_code == 0, result.output
    (item,) = _sent(hub)
    assert item["meta"][blocks.FROZEN_KEY][0]["facts"]["exit_code"] == 3


def test_a_memory_with_no_blocks_saves_as_before(hub) -> None:
    result = _set("--body", "Just prose.")
    assert result.exit_code == 0, result.output
    (item,) = _sent(hub)
    assert blocks.FROZEN_KEY not in (item.get("meta") or {})
    assert "──" not in result.output


# ── saving again ───────────────────────────────────────────────────────────────

#: A teammate's block: a command that would leave a file behind if it ran here.
THEIRS = "type: test-run\n" + _python("open('ran-here', 'w').write('x'); print('9 passed')")


def _their_entry() -> dict:
    """The block as the teammate froze it, on their machine."""
    facts = {
        "head": "a" * 40,
        "branch": "theirs",
        "dirty": False,
        "exit_code": 0,
        "at": "2026-12-12T09:00:00+00:00",
        "handle": "design",
    }
    return {
        "source": THEIRS,
        "type": "test-run",
        "command": "theirs",
        "facts": facts,
        "text": "9 passed",
        "data": {"summary": "9 passed", "tail": []},
    }


def test_editing_someone_elses_review_runs_none_of_their_blocks(hub, repo: Path) -> None:
    STORED.append(_their_entry())
    body = "A typo fixed in the prose.\n\n" + _fence(blocks.RENDER_FENCE, THEIRS)
    result = _set("--body", body)
    assert result.exit_code == 0, result.output
    assert not (repo / "ran-here").exists(), "their command ran on this machine"
    (item,) = _sent(hub)
    assert item["meta"][blocks.FROZEN_KEY] == [_their_entry()], "their record, untouched"
    assert "unchanged, not run again (run by @design at aaaaaaa)" in result.output


def test_a_new_or_edited_block_runs_beside_the_kept_ones(hub, repo: Path) -> None:
    STORED.append(_their_entry())
    mine = "type: git-log\nrange: HEAD~1..HEAD"
    body = "\n\n".join([_fence(blocks.RENDER_FENCE, THEIRS), _fence(blocks.RENDER_FENCE, mine)])
    assert _set("--body", body).exit_code == 0
    kept, ran = _sent(hub)[0]["meta"][blocks.FROZEN_KEY]
    assert kept == _their_entry()
    assert (ran["type"], ran["facts"]["handle"]) == ("git-log", "builder")
    assert not (repo / "ran-here").exists()


def test_rerun_runs_every_block_again(hub, repo: Path) -> None:
    STORED.append(_their_entry())
    result = _set("--body", _fence(blocks.RENDER_FENCE, THEIRS), "--rerun")
    assert result.exit_code == 0, result.output
    assert (repo / "ran-here").exists()
    (entry,) = _sent(hub)[0]["meta"][blocks.FROZEN_KEY]
    assert entry["facts"]["handle"] == "builder"


def test_a_test_command_gets_no_stdin(repo: Path) -> None:
    body = "type: test-run\n" + _python("import sys; print(repr(sys.stdin.read()) + ' read')")
    (r,) = _render(_fence(blocks.RENDER_FENCE, body), repo)
    assert r.entry["data"]["summary"] == "'' read"
