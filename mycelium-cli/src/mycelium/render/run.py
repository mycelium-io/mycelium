# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Running a memory's ``mycelium-render`` blocks once, on save.

Each type fixes its command; a block gives only arguments (a range, a path,
the test command). Nothing goes through a shell, and an argument that could
be read as an option is refused, so a block runs what its type says and
nothing else. A block whose command fails still freezes, with its exit code
and the error, and the save goes through; a block the save can't use at all
(an unknown type, a missing argument) stops the save and says which.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mycelium.render import facts, git_diff, git_log, git_show, git_tree, test_run
from mycelium.render.blocks import (
    INTERACTIVE,
    Block,
    BlockError,
    check_interactive,
    find_blocks,
)

#: The largest one block's frozen entry may be, and all of a memory's together,
#: in bytes of JSON. Over either, the save stops and names the block.
BLOCK_LIMIT = 64 * 1024
TOTAL_LIMIT = 256 * 1024

#: How long a test run may take before it's stopped and frozen as such.
TEST_TIMEOUT_S = 15 * 60

#: The exit codes a run that never finished freezes with, as a shell would.
NOT_FOUND, TIMED_OUT = 127, 124

TYPES = ("git-tree", "git-diff", "git-show", "git-log", "test-run")

#: The arguments each type needs, and the ones it may take.
ARGUMENTS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "git-tree": (("range",), ()),
    "git-diff": (("range",), ("paths",)),
    "git-show": (("at", "path"), ("lines",)),
    "git-log": (("range",), ()),
    "test-run": (("run",), ()),
}

_CONTROL = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|[\x00-\x08\x0b-\x1f\x7f]")


@dataclass
class Rendered:
    """One render block and the entry it freezes: run now, or ``kept`` from
    the memory's last version because its source didn't change."""

    block: Block
    entry: dict[str, Any]
    kept: bool = False

    @property
    def size(self) -> int:
        return len(json.dumps(self.entry, ensure_ascii=False).encode())


@dataclass
class Outcome:
    """What one block's command produced."""

    command: str
    exit_code: int | None
    data: dict[str, Any] | None
    text: str


def plain(text: str) -> str:
    """Text as the contract allows it: no escape sequences, no control
    characters but newlines, tabs as spaces."""
    return _CONTROL.sub("", text.expandtabs(4))


def _arg(block: Block, key: str, *, required: bool = True) -> str:
    value = block.fields.get(key, "")
    if not value:
        if required:
            msg = f"{block.label} needs `{key}:`"
            raise BlockError(msg)
        return ""
    if value.startswith("-"):
        msg = f"{block.label}: `{key}: {value}` can't start with '-'"
        raise BlockError(msg)
    return value


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return facts.git(["-c", "core.quotepath=off", *args], cwd)


def _failed(command: str, done: subprocess.CompletedProcess[str]) -> Outcome:
    said = (done.stderr or done.stdout).strip() or "it said nothing"
    return Outcome(command, done.returncode, None, f"$ {command}\nexit {done.returncode}\n{said}")


def _generated(cwd: Path, paths: list[str]) -> frozenset[str]:
    """The paths git's attributes mark ``linguist-generated``."""
    if not paths:
        return frozenset()
    done = _git(cwd, "check-attr", "-z", "linguist-generated", "--", *paths)
    fields = done.stdout.split("\0")
    return frozenset(
        fields[i] for i in range(0, len(fields) - 2, 3) if fields[i + 2] in ("set", "true")
    )


def _changes(cwd: Path, rng: str, paths: list[str]) -> tuple[str, str, frozenset[str]] | Outcome:
    """A range's ``--name-status`` and ``--numstat``, and which of its files
    are generated; or the failure, as its outcome."""
    tail = ["--end-of-options", rng, "--", *paths]
    names = _git(cwd, "diff", "--name-status", "-M", "-z", *tail)
    if names.returncode != 0:
        return _failed(f"git diff --name-status -M {rng}", names)
    counts = _git(cwd, "diff", "--numstat", "-M", "-z", *tail)
    changed = [p for p in names.stdout.split("\0") if p and not re.fullmatch(r"[A-Z]\d*", p)]
    return names.stdout, counts.stdout, _generated(cwd, changed)


def _paths(block: Block) -> list[str]:
    raw = _arg(block, "paths", required=False)
    out = [p for p in re.split(r"[\s,]+", raw) if p]
    if any(p.startswith("-") for p in out):
        msg = f"{block.label}: a path in `paths:` can't start with '-'"
        raise BlockError(msg)
    return out


def _git_tree(block: Block, cwd: Path) -> Outcome:
    rng = _arg(block, "range")
    command = f"git diff --name-status --numstat -M {rng}"
    got = _changes(cwd, rng, [])
    if isinstance(got, Outcome):
        return got
    data = git_tree.tree_of(*got)
    return Outcome(command, None, data, git_tree.text_of(data))


def _git_diff(block: Block, cwd: Path) -> Outcome:
    rng, paths = _arg(block, "range"), _paths(block)
    command = shlex.join(["git", "diff", "-M", rng, *(["--", *paths] if paths else [])])
    got = _changes(cwd, rng, paths)
    if isinstance(got, Outcome):
        return got
    patch = _git(
        cwd, "diff", "--no-color", "--no-ext-diff", "-M", "--end-of-options", rng, "--", *paths
    )
    if patch.returncode != 0:
        return _failed(command, patch)
    data = git_diff.diff_of(*got[:2], patch.stdout, got[2])
    return Outcome(command, None, data, git_diff.text_of(data))


def _git_show(block: Block, cwd: Path) -> Outcome:
    at, path, spec = _arg(block, "at"), _arg(block, "path"), _arg(block, "lines", required=False)
    try:
        git_show.line_range(spec)
    except git_show.LinesError as e:
        raise BlockError(f"{block.label}: {e}") from e
    command = f"git show {at}:{path}" + (f" (lines {spec})" if spec else "")
    sha = _git(cwd, "rev-parse", "--verify", "--end-of-options", f"{at}^{{commit}}")
    if sha.returncode != 0:
        return _failed(command, sha)
    shown = _git(cwd, "show", "--no-color", f"{sha.stdout.strip()}:{path}")
    if shown.returncode != 0:
        return _failed(command, shown)
    data = git_show.excerpt_of(shown.stdout, path, sha.stdout.strip(), spec)
    return Outcome(command, None, data, git_show.text_of(data))


def _git_log(block: Block, cwd: Path) -> Outcome:
    rng = _arg(block, "range")
    command = f"git log {rng}"
    done = _git(
        cwd, "log", "--no-color", f"--format={git_log.FORMAT}", "--end-of-options", rng, "--"
    )
    if done.returncode != 0:
        return _failed(command, done)
    data = git_log.parse_log(done.stdout)
    return Outcome(command, None, data, git_log.text_of(data))


def _test_run(block: Block, cwd: Path) -> Outcome:
    command = _arg(block, "run")
    try:
        argv = shlex.split(command)
    except ValueError as e:
        raise BlockError(f"{block.label}: `run:` doesn't parse as a command ({e})") from e
    try:
        # No stdin: a runner that sees a terminal there turns on watch mode
        # and would wait until the timeout.
        done = subprocess.run(
            argv,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=TEST_TIMEOUT_S,
            check=False,
        )
    except FileNotFoundError:
        return Outcome(
            command, NOT_FOUND, None, f"$ {command}\nexit {NOT_FOUND}\n{argv[0]}: not found"
        )
    except subprocess.TimeoutExpired:
        said = f"stopped after {TEST_TIMEOUT_S // 60} minutes"
        return Outcome(command, TIMED_OUT, None, f"$ {command}\nexit {TIMED_OUT}\n{said}")
    output = done.stdout + ("\n" + done.stderr if done.stderr else "")
    data = {
        "summary": test_run.summary_of(output),
        "tail": test_run.tail_of(output) if done.returncode != 0 else [],
    }
    return Outcome(command, done.returncode, data, test_run.text_of(command, data, done.returncode))


_RUN = {
    "git-tree": _git_tree,
    "git-diff": _git_diff,
    "git-show": _git_show,
    "git-log": _git_log,
    "test-run": _test_run,
}


def check_blocks(markdown: str) -> list[Block]:
    """Every block in ``markdown``, refusing one the save can't use before
    anything runs."""
    blocks = find_blocks(markdown)
    for block in blocks:
        if block.interactive:
            check_interactive(block)
        elif block.kind not in _RUN:
            got = f"`type: {block.kind}`" if block.kind else "no `type:`"
            msg = f"{block.label} has {got}; a block's type is one of {', '.join(TYPES + INTERACTIVE)}"
            raise BlockError(msg)
        else:
            needed, _ = ARGUMENTS[block.kind]
            for key in needed:
                _arg(block, key)
    return blocks


def kept_entries(stored: object) -> dict[str, dict[str, Any]]:
    """A memory's stored ``mycelium-render`` entries, by their source."""
    out: dict[str, dict[str, Any]] = {}
    for entry in stored if isinstance(stored, list) else []:
        if not isinstance(entry, dict):
            continue
        fields: dict[str, Any] = {str(k): v for k, v in entry.items()}
        source = fields.get("source")
        if isinstance(source, str) and fields.get("type") in TYPES:
            out[source] = fields
    return out


def render(
    blocks: list[Block],
    cwd: Path,
    handle: str,
    *,
    kept: dict[str, dict[str, Any]] | None = None,
) -> list[Rendered]:
    """Freeze each render block. One whose source matches an entry in
    ``kept`` (the memory's last version) keeps that entry and runs nothing:
    editing someone's review never runs their commands on your machine, nor
    puts your checkout's facts over theirs. The rest run once. A test command
    runs in ``cwd``, where the agent is; a git type runs from the top of the
    checkout, so a path in it reads the same as the paths git prints."""
    kept = kept or {}
    shared = facts.run_facts(cwd, handle)
    in_checkout = facts.top_of(cwd)
    top = Path(in_checkout or cwd)
    # Where each command ran, from the top: a test-run's output names files
    # from there, so a reader can link them.
    here = facts.dir_from(top, cwd) if in_checkout else None
    out: list[Rendered] = []
    for block in blocks:
        if block.interactive:
            continue
        if (old := kept.get(block.source)) is not None and old["type"] == block.kind:
            out.append(Rendered(block, old, kept=True))
            continue
        got = _RUN[block.kind](block, cwd if block.kind == "test-run" else top)
        entry = {
            "source": block.source,
            "type": block.kind,
            "command": got.command,
            "facts": {
                "head": shared["head"],
                "branch": shared["branch"],
                "dirty": shared["dirty"],
                "exit_code": got.exit_code,
                "at": shared["at"],
                "handle": shared["handle"],
                "repo": shared["repo"],
                "dir": (here if block.kind == "test-run" else "") if in_checkout else None,
            },
            "text": plain(got.text),
            "data": got.data,
        }
        out.append(Rendered(block, entry))
    return out


def check_limits(rendered: list[Rendered]) -> None:
    """Stop a save whose frozen output is too large, naming the block."""
    for r in rendered:
        if r.size > BLOCK_LIMIT:
            msg = (
                f"{r.block.label} froze {_kb(r.size)}, over the {_kb(BLOCK_LIMIT)} a block may hold; "
                "narrow it (a shorter range, fewer paths or lines) and save again"
            )
            raise BlockError(msg)
    total = sum(r.size for r in rendered)
    if total > TOTAL_LIMIT:
        biggest = max(rendered, key=lambda r: r.size)
        msg = (
            f"the blocks froze {_kb(total)} together, over the {_kb(TOTAL_LIMIT)} a memory may hold; "
            f"the largest is {biggest.block.label} at {_kb(biggest.size)}"
        )
        raise BlockError(msg)


def _kb(n: int) -> str:
    return f"{n / 1024:.1f} KB"


def _kept_note(r: Rendered) -> str:
    """Says a block wasn't run, and whose run it shows."""
    if not r.kept:
        return ""
    f = r.entry.get("facts") or {}
    who = f" by @{f['handle']}" if f.get("handle") else ""
    at = f" at {str(f['head'])[:7]}" if f.get("head") else ""
    return f", unchanged, not run again (run{who}{at})"


def sizes(rendered: list[Rendered]) -> list[str]:
    """One line per block for ``--dry-run``: its label, size, and exit code."""
    lines = []
    for r in rendered:
        code = r.entry["facts"]["exit_code"]
        ran = "" if code is None else f", exit {code}"
        over = ", over the limit" if r.size > BLOCK_LIMIT else ""
        lines.append(f"{r.block.label}: {_kb(r.size)}{ran}{over}{_kept_note(r)}")
    total = sum(r.size for r in rendered)
    lines.append(f"total: {_kb(total)} of {_kb(TOTAL_LIMIT)} ({_kb(BLOCK_LIMIT)} a block)")
    return lines


def digest(blocks: list[Block], rendered: list[Rendered]) -> str:
    """What the save froze, as text, for the agent to check its prose against,
    and what it left for a reader to act on."""
    by_block = {id(r.block): r for r in rendered}
    parts: list[str] = []
    for block in blocks:
        if (r := by_block.get(id(block))) is not None:
            parts.append(f"── {block.label}{_kept_note(r)} ──\n{r.entry['text']}")
        else:
            who = block.fields["for"].lstrip("@")
            said = block.text if block.kind == "check" else block.fields["title"]
            parts.append(f"── {block.label} ── for @{who}\n{said}")
    return "\n\n".join(parts)
