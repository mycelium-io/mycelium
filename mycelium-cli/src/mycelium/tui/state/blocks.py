# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's frozen blocks, as the TUI draws them in place of their fences.

An agent writes a ``mycelium-render`` fence in a memory, and ``memory set``
runs it once on the agent's own checkout and keeps what it found in the
memory's frontmatter: the command, the run's facts and what came out, as
rows for a surface to draw. The TUI runs nothing. It matches each fence to
its frozen block by the fence's text, and a fence with no block yet is drawn
as the source it is.

A ``git-tree`` is laid out here (:func:`tree_rows`): files under their
folder, each test under the file it tests.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

#: The fence language of a block ``memory set`` runs.
FENCE = "mycelium-render"


class FileStatus(Enum):
    ADDED = "added"
    MODIFIED = "modified"
    DELETED = "deleted"
    RENAMED = "renamed"
    COPIED = "copied"


#: How a row names a file's change.
STATUS_WORDS = {
    FileStatus.ADDED: "new",
    FileStatus.MODIFIED: "changed",
    FileStatus.DELETED: "deleted",
    FileStatus.RENAMED: "renamed",
    FileStatus.COPIED: "copied",
}


@dataclass(frozen=True)
class Facts:
    """Where and when the command ran: the agent's checkout at save."""

    head: str | None = None
    branch: str | None = None
    #: Whether the checkout had uncommitted changes; None when it wasn't said.
    dirty: bool | None = None
    exit_code: int | None = None
    at: datetime | None = None
    handle: str | None = None


@dataclass(frozen=True)
class TreeFile:
    path: str
    status: FileStatus
    #: Lines added and removed; None for a binary file, which git doesn't count.
    added: int | None = 0
    deleted: int | None = 0
    #: The source file this one tests, so it's drawn under that file.
    test_of: str | None = None


@dataclass(frozen=True)
class Folded:
    """Noise kept off the tree: lock files, generated files."""

    label: str
    #: The paths folded under the label.
    files: tuple[str, ...] = ()
    added: int = 0
    deleted: int = 0


@dataclass(frozen=True)
class Totals:
    """The whole change, folded files included."""

    files: int
    added: int
    deleted: int


@dataclass(frozen=True)
class Tree:
    files: tuple[TreeFile, ...] = ()
    folded: tuple[Folded, ...] = ()
    totals: Totals | None = None


@dataclass(frozen=True)
class Run:
    summary: str
    #: The last lines of the run's output.
    tail: tuple[str, ...] = ()


@dataclass(frozen=True)
class Block:
    """One fence's frozen result."""

    #: The fence's text as written, which matches it to its fence.
    source: str
    type: str
    command: str
    facts: Facts
    #: Its plain-text form, drawn for a type the TUI doesn't know.
    text: str = ""
    #: What a type the TUI knows draws from.
    drawn: Tree | Run | None = None


def weight(file: TreeFile) -> int:
    """How many lines a file changed, for its bar; a binary file none."""
    return (file.added or 0) + (file.deleted or 0)


def source_key(source: str) -> str:
    """A fence's text as it's matched: without the newline that ends it."""
    return source.rstrip("\n")


def passed(block: Block) -> bool | None:
    """Whether a run passed, by its exit code; None when it wasn't said."""
    code = block.facts.exit_code
    return None if code is None else code == 0


class RowKind(Enum):
    FOLDER = "folder"
    FILE = "file"
    TEST = "test"


@dataclass(frozen=True)
class TreeRow:
    depth: int
    name: str
    kind: RowKind
    #: The file behind a file or test row; None for a folder.
    file: TreeFile | None = None


def tree_rows(tree: Tree) -> list[TreeRow]:
    """The tree, top to bottom: each folder, then its files by name, each
    followed by the tests of it. A test whose source isn't in the change is
    a file of its own folder."""
    paths = {f.path for f in tree.files}
    tests: dict[str, list[TreeFile]] = {}
    for f in tree.files:
        if f.test_of and f.test_of in paths and f.test_of != f.path:
            tests.setdefault(f.test_of, []).append(f)
    tested = {t.path for listed in tests.values() for t in listed}
    folders: dict[str, list[TreeFile]] = {}
    for f in tree.files:
        if f.path not in tested:
            folders.setdefault(posixpath.dirname(f.path), []).append(f)
    rows: list[TreeRow] = []
    for folder in sorted(folders):
        depth = 0
        if folder:
            rows.append(TreeRow(0, folder + "/", RowKind.FOLDER))
            depth = 1
        for f in sorted(folders[folder], key=lambda f: f.path):
            rows.append(TreeRow(depth, posixpath.basename(f.path), RowKind.FILE, f))
            rows.extend(
                TreeRow(depth + 1, _name_under(t.path, folder), RowKind.TEST, t)
                for t in sorted(tests.get(f.path, ()), key=lambda t: t.path)
            )
    return rows


def _name_under(path: str, folder: str) -> str:
    """A test's name beneath its source's folder: relative when it's inside
    it, else its whole path, so a test elsewhere still says where it is."""
    if folder and path.startswith(folder + "/"):
        return path[len(folder) + 1 :]
    return path
