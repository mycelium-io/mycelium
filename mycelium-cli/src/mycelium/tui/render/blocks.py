# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A frozen block drawn in place of its fence (:mod:`..state.blocks`).

It reads like a code block, on the same background: a caption with the
command and the type, what the run found, then a dim byline of where and
when it ran. A ``git-tree`` is drawn from its rows, with the change, the
count and a bar in columns that line up; a ``test-run`` is its summary
line, green or red by its exit code, then the last lines it printed. A type
the TUI doesn't know is its plain text. The body folds after
:data:`~.markdown.CODE_FOLD` lines, as a code block does.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from rich.cells import cell_len
from rich.console import Group, RenderableType
from rich.segment import Segment
from rich.style import Style
from rich.text import Text

from mycelium.tui.render.pieces import Labelled, from_the_left
from mycelium.tui.render.when import ago
from mycelium.tui.state.blocks import (
    STATUS_WORDS,
    Block,
    FileStatus,
    Folded,
    RowKind,
    Run,
    Tree,
    TreeFile,
    TreeRow,
    passed,
    tree_rows,
    weight,
)

if TYPE_CHECKING:
    from rich.console import Console, ConsoleOptions, RenderResult

    from mycelium.tui.render.palette import Palette

#: The cells a tree row's bar takes at its longest.
BAR = 10
#: How long a commit is shown, as ``git`` shortens one.
SHORT_HEAD = 7
_STATUS_WIDTH = max(len(w) for w in STATUS_WORDS.values())
_APART = " · "


def draw(  # noqa: PLR0913 - what a block is drawn from
    block: Block,
    palette: Palette,
    *,
    fold: int | None,
    now: datetime | None = None,
) -> RenderableType:
    """``block``, its body cut to ``fold`` lines (None for all of it)."""
    p = palette
    rows: list[RenderableType] = [_caption(block, p)]
    body = _body(block, p)
    if fold is not None and len(body) > fold:
        hidden = len(body) - fold + 1
        body = [*body[: fold - 1], _more(hidden, p)]
    rows += body
    if isinstance(block.drawn, Tree) and (ending := _ending(block.drawn)):
        rows.append(_line(_Joined(ending, Style(color=p.faint)), p))
    rows.append(_line(_Joined(facts(block, now), Style(color=p.faint)), p))
    return Group(*rows)


def not_rendered(palette: Palette) -> RenderableType:
    """The quiet note under a fence that has no frozen block yet."""
    return _line(Text("not rendered yet", Style(color=palette.faint, italic=True)), palette)


def byline(block: Block, now: datetime | None) -> str:
    """``as of d9bc967 · tui/notice-actions · @tui · 2h · exit 0``."""
    return _APART.join(facts(block, now))


def facts(block: Block, now: datetime | None) -> list[str]:
    """What the byline says, fact by fact; "frozen at save" when nothing was."""
    f = block.facts
    said: list[str] = []
    if f.head:
        said.append(f"as of {f.head[:SHORT_HEAD]}")
    if f.branch:
        said.append(f.branch)
    if f.dirty:
        said.append("uncommitted changes")
    if f.handle:
        said.append(f"@{f.handle}")
    if now is not None and (when := ago(f.at, now)):
        said.append(when)
    if block.type == "test-run" and f.exit_code is not None:
        said.append(f"exit {f.exit_code}")
    return said or ["frozen at save"]


def _caption(block: Block, p: Palette) -> RenderableType:
    command = Text(f"$ {block.command}" if block.command else "", Style(color=p.faint))
    return _line(Labelled(command, Text(block.type, Style(color=p.accent))), p)


def _body(block: Block, p: Palette) -> list[RenderableType]:
    match block.drawn:
        case Tree() as tree:
            rows = tree_rows(tree)
            columns = _Columns.of(tree, rows)
            return [_line(_TreeLine(row, columns, p), p) for row in rows]
        case Run() as run:
            return _run(block, run, p)
    return [_line(Text(line, Style(color=p.code_fg)), p) for line in _lines(block.text)]


def _run(block: Block, run: Run, p: Palette) -> list[RenderableType]:
    ok = passed(block)
    color = p.fg if ok is None else p.green if ok else p.red
    out = [_line(Text(run.summary, Style(color=color, bold=True)), p)]
    out += [_line(Text(line, Style(color=p.dim)), p) for line in run.tail]
    return out


def _ending(tree: Tree) -> list[str]:
    """What closes a tree: ``folded: lockfiles 1 file +1902 −47``, then
    ``5 files changed +2395 −52``."""
    said = [_folded(f) for f in tree.folded]
    if said:
        said[0] = f"folded: {said[0]}"
    if (t := tree.totals) is not None:
        said.append(f"{_files(t.files)} changed {_count_of(t.added, t.deleted)}".rstrip())
    return said


def _folded(folded: Folded) -> str:
    said = [folded.label]
    if folded.files:
        said.append(_files(len(folded.files)))
    if counted := _count_of(folded.added, folded.deleted):
        said.append(counted)
    return " ".join(said)


def _files(n: int) -> str:
    return f"{n} file" if n == 1 else f"{n} files"


def _more(hidden: int, p: Palette) -> RenderableType:
    more = Text()
    more.append("⋯ ", Style(color=p.accent))
    more.append(f"{hidden} more lines", Style(color=p.dim))
    return _line(more, p)


def _line(body: RenderableType, p: Palette) -> RenderableType:
    """A line of the block on its background."""
    return _Backed(body, p.code)


def _lines(text: str) -> list[str]:
    return text.rstrip("\n").expandtabs(4).split("\n") if text.strip() else []


def count(file: TreeFile) -> str:
    """A file's lines changed: ``358`` new, ``−40`` gone, else ``+5 −3``;
    ``binary`` for a file git doesn't count in lines."""
    if file.added is None or file.deleted is None:
        return "binary"
    match file.status:
        case FileStatus.ADDED:
            return str(file.added)
        case FileStatus.DELETED:
            return f"−{file.deleted}"
    return _count_of(file.added, file.deleted)


def _count_of(added: int, deleted: int) -> str:
    parts = ([f"+{added}"] if added else []) + ([f"−{deleted}"] if deleted else [])
    return " ".join(parts)


def bar(file: TreeFile, heaviest: int) -> int:
    """How many cells of :data:`BAR` a file's bar takes, against the
    heaviest file's: at least one for any change."""
    lines = weight(file)
    if lines <= 0 or heaviest <= 0:
        return 0
    return max(1, round(BAR * lines / heaviest))


class _Joined:
    """Parts joined by `` · ``, broken onto a new line only between parts, so
    a fact is never split across lines. A part wider than the line wraps."""

    def __init__(self, parts: list[str], style: Style) -> None:
        self.parts, self.style = parts, style

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        lines: list[str] = []
        for part in self.parts:
            joined = f"{lines[-1]}{_APART}{part}" if lines else part
            if lines and cell_len(joined) <= options.max_width:
                lines[-1] = joined
            else:
                lines.append(part)
        yield Text("\n".join(lines), self.style)


class _Backed:
    """``body`` on ``bg`` the whole width across, one cell in on each side,
    as a code block is: a long line wraps inside it."""

    def __init__(self, body: RenderableType, bg: str) -> None:
        self.body, self.bg = body, Style(bgcolor=bg)

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        inner = options.update_width(max(1, options.max_width - 2))
        for line in console.render_lines(self.body, inner, pad=True):
            yield Segment(" ", self.bg)
            for seg in line:
                yield Segment(seg.text, (seg.style or Style()) + self.bg)
            yield Segment(" ", self.bg)
            yield Segment.line()


@dataclass(frozen=True)
class _Columns:
    """What every row of one tree lines up by."""

    #: The most lines any file changed, which a full bar stands for.
    heaviest: int
    #: The widest count, which the count column is set to.
    count_width: int
    #: The widest indented name, which decides whether the bar fits.
    widest: int

    @classmethod
    def of(cls, tree: Tree, rows: list[TreeRow]) -> _Columns:
        return cls(
            heaviest=max((weight(f) for f in tree.files), default=0),
            count_width=max((cell_len(count(f)) for f in tree.files), default=0),
            widest=max(
                (2 * r.depth + cell_len(r.name) for r in rows if r.file is not None), default=0
            ),
        )


class _TreeLine:
    """One row of a ``git-tree``: its name indented by depth, then the change,
    the count and the bar in columns. A narrow peek drops the bar before it
    cuts a name: the bar is drawn only while every name fits beside it."""

    def __init__(self, row: TreeRow, columns: _Columns, p: Palette) -> None:
        self.row, self.columns, self.p = row, columns, p

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        p, row = self.p, self.row
        width = options.max_width
        indent = "  " * row.depth
        style = Style(color=_name_color(row, p))
        if (file := row.file) is None:
            # A folder is all name, and its end tells one from another.
            yield Text(indent + from_the_left(row.name, max(1, width - len(indent))), style)
            return
        c = self.columns
        columns = 2 + _STATUS_WIDTH + 2 + c.count_width
        bar_cells = BAR + 2 if width - columns - BAR - 2 >= c.widest else 0
        name_room = max(1, width - columns - bar_cells - len(indent))
        name = Text(row.name, style)
        name.truncate(name_room, overflow="ellipsis")
        line = Text(indent) + name
        line.append(" " * (name_room - name.cell_len + 2))
        word = STATUS_WORDS[file.status]
        line.append(word.rjust(_STATUS_WIDTH), Style(color=_status_color(file.status, p)))
        line.append("  " + count(file).rjust(c.count_width), Style(color=p.dim))
        if bar_cells:
            line.append("  " + "━" * bar(file, c.heaviest), Style(color=p.accent))
        line.no_wrap = True
        line.overflow = "crop"
        yield line


def _name_color(row: TreeRow, p: Palette) -> str:
    match row.kind:
        case RowKind.FOLDER | RowKind.TEST:
            return p.dim
    return p.fg


def _status_color(status: FileStatus, p: Palette) -> str:
    match status:
        case FileStatus.ADDED:
            return p.green
        case FileStatus.DELETED:
            return p.red
    return p.faint
