# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The board's rows, in the app's words (``lib/board/people.ts``).

Every row is the same shape, as on the app's board: the title and who has it,
then one human line and where it stands, as a word in one color, with how long
ago it moved. Color only where it means something: red for what's stopped,
the accent and yellow for what needs you, everything else muted.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from rich.console import RenderableType
from rich.style import Style
from rich.table import Table
from rich.text import Text

from mycelium.tui.render import peek
from mycelium.tui.render.markdown import first_line
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.peek import Line
from mycelium.tui.render.when import ago
from mycelium.tui.state.board import (
    Board,
    Epic,
    Part,
    PartState,
    Sections,
    Waiting,
    WaitingKind,
)
from mycelium.tui.state.model import Handle

#: How long a thread can go without a word before a running task reads as quiet.
QUIET_AFTER = timedelta(hours=3)

#: A state as a word (``STANDING``).
STANDING = {
    PartState.DONE: "Done",
    PartState.BLOCKED: "Blocked",
    PartState.WAITING: "Waiting",
    PartState.WORKING: "Working",
    PartState.OPEN: "Not started",
    PartState.UNKNOWN: "Unknown",
}
#: Why something waits on you, as a word (``WAITING_STANDING``).
WAITING_STANDING = {
    WaitingKind.APPROVE: "Approve?",
    WaitingKind.ASK: "Asks you",
    WaitingKind.TURN: "Your turn",
    WaitingKind.TASK: "Yours",
    WaitingKind.UNKNOWN: "For you",
}
#: A part's mark in an epic's path, as the CLI's ``board`` draws it.
MARKS = {
    PartState.DONE: "✓",
    PartState.BLOCKED: "⊘",
    PartState.WAITING: "○",
    PartState.WORKING: "●",
    PartState.OPEN: "○",
    PartState.UNKNOWN: "?",
}


def lines(
    board: Board, sections: Sections, palette: Palette, you: Handle | None, now: datetime
) -> list[Line]:
    """The peek, top to bottom."""
    p = palette
    titles = board.titles()
    out = [peek.head("Board", Text(summary(board, sections), Style(color=p.dim)), p)]
    if sections.waiting:
        out.append(peek.heading("Waiting on you", len(sections.waiting), p))
        out += [_waiting(w, p, you) for w in sections.waiting]
    if sections.epics or sections.running:
        out.append(peek.heading("In this room", None, p))
        for epic in sections.epics:
            out += _epic(epic, p, titles, you, now)
        out += [_task(t, p, titles, you, now) for t in sections.running]
    if sections.next:
        out.append(peek.heading("Up next", len(sections.next), p))
        out += [_task(t, p, titles, you, now) for t in sections.next]
    if sections.empty:
        out.append(peek.quiet("Nothing on the board yet.", p))
    return out


def summary(board: Board, sections: Sections) -> str:
    """The line that opens the board, in sentences."""
    working = sum(
        p.state is PartState.WORKING
        for p in (*(q for e in board.epics for q in e.path), *sections.running)
    )
    count = len(sections.waiting)
    said = [
        "Nothing needs you."
        if not count
        else f"{count} {'thing needs' if count == 1 else 'things need'} you."
    ]
    if working:
        said.append(
            "1 task is being worked on."
            if working == 1
            else f"{working} tasks are being worked on."
        )
    if sections.next:
        said.append(f"{len(sections.next)} {'is' if len(sections.next) == 1 else 'are'} up next.")
    return " ".join(said)


def who_has_it(part: Part, you: Handle | None) -> str | None:
    who = part.holder or part.assignee
    if not who:
        return None
    return "you" if you and who == you else f"@{who}"


def human_line(part: Part, titles: Mapping[str, str]) -> str:
    """The latest thing said in its thread, else why it can't go on."""
    if part.latest:
        own = part.latest.sender == (part.holder or part.assignee)
        return part.latest.text if own else f"{part.latest.sender}: {part.latest.text}"
    if part.state is PartState.BLOCKED:
        if part.blocked_by:
            return f"Blocked by {part.blocked_by}"
        return "It failed and needs a fix" if part.key.startswith("failed/") else ""
    if part.state is PartState.WAITING:
        return starts_after(part, titles)
    return ""


def starts_after(part: Part, titles: Mapping[str, str]) -> str:
    if not part.waiting_on:
        return ""
    if len(part.waiting_on) == 1:
        return f"Starts after {titles.get(part.waiting_on[0], part.waiting_on[0])}"
    return f"Starts after {len(part.waiting_on)} other tasks"


def epic_line(epic: Epic, titles: Mapping[str, str]) -> str:
    """The newest thing said in any of an epic's parts."""
    said = [p for p in epic.path if p.latest]
    if not said:
        return ""
    return human_line(
        max(said, key=lambda p: _moved(p) or datetime.min.replace(tzinfo=UTC)), titles
    )


def waiting_word(item: Waiting) -> str:
    if item.kind is WaitingKind.APPROVE and item.ask_kind == "choose":
        return "Pick"
    if item.kind is WaitingKind.APPROVE and item.ask_kind == "question":
        return "Answer?"
    return WAITING_STANDING[item.kind]


def waiting_title(item: Waiting) -> str:
    if not item.title and item.kind is WaitingKind.APPROVE and item.text:
        return first_line(item.text)
    return item.title or "A message in the room"


def waiting_line(item: Waiting, you: Handle | None) -> str:
    if item.kind is WaitingKind.ASK:
        text = item.text or ""
        if you:
            text = re.sub(rf"^@!?{re.escape(you)}\b[,:]?\s*", "", text, flags=re.IGNORECASE)
        if not text:
            return f"{item.sender} asked you something"
        return text[:1].upper() + text[1:] if text != item.text else text
    if item.kind is WaitingKind.TURN:
        return f"{item.sender or 'A flow'} is waiting on you"
    if item.kind is WaitingKind.APPROVE:
        return first_line(item.text or "") if item.title else "In the room"
    return item.text or ""


def is_quiet(part: Part, now: datetime) -> bool:
    moved = _moved(part)
    return part.state is PartState.WORKING and moved is not None and now - moved >= QUIET_AFTER


# ── Drawing ─────────────────────────────────────────────────────────────────


def _row(  # noqa: PLR0913 - the parts of one row
    title: str, who: str | None, line: str, word: str, tone: str, moved: str, p: Palette
) -> RenderableType:
    grid = Table.grid(expand=True, padding=(0, 2), pad_edge=False)
    grid.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    grid.add_column(justify="right", no_wrap=True)
    grid.add_row(Text(title, Style(color=p.fg, bold=True)), Text(who or "", Style(color=p.accent2)))
    state = Text(word, Style(color=tone))
    if moved:
        state.append(f" · {moved}", Style(color=p.faint))
    grid.add_row(Text(line, Style(color=p.dim)), state)
    return grid


def _waiting(item: Waiting, p: Palette, you: Handle | None) -> Line:
    tone = p.yellow if item.kind is WaitingKind.APPROVE else p.accent
    who = f"@{item.sender}" if item.sender else None
    drawn = _row(waiting_title(item), who, waiting_line(item, you), waiting_word(item), tone, "", p)
    return Line(drawn, item.episode, key=f"waiting:{item.kind}:{item.key or item.text}")


def _task(
    part: Part, p: Palette, titles: Mapping[str, str], you: Handle | None, now: datetime
) -> Line:
    quiet = is_quiet(part, now)
    word = "Quiet" if quiet else STANDING[part.state]
    tone = p.red if part.state is PartState.BLOCKED else p.yellow if quiet else p.dim
    moved = ago(_moved(part), now)
    drawn = _row(part.title, who_has_it(part, you), human_line(part, titles), word, tone, moved, p)
    return Line(drawn, part.episode, key=part.key, names=part.key)


def _epic(
    epic: Epic, p: Palette, titles: Mapping[str, str], you: Handle | None, now: datetime
) -> list[Line]:
    lead = f"@{epic.lead}" if epic.lead else who_has_it(epic.part, you)
    head = _row(
        epic.part.title,
        lead,
        epic_line(epic, titles),
        f"{epic.done} of {epic.total} done",
        p.dim,
        "",
        p,
    )
    out = [Line(head, epic.part.episode, key=epic.part.key, names=epic.part.key)]
    for step, part in epic.in_order():
        out.append(
            Line(
                _step(step, part, p, you),
                part.episode,
                key=f"{epic.part.key}>{part.key}",
                names=part.key,
            )
        )
    return out


def _step(step: int, part: Part, p: Palette, you: Handle | None) -> RenderableType:
    """One part of an epic, under it: its step, its mark, its title, who has it."""
    tone = {PartState.DONE: p.green, PartState.BLOCKED: p.red, PartState.WORKING: p.accent}
    mark = Text(f"  {step} ", Style(color=p.faint))
    mark.append(MARKS[part.state], Style(color=tone.get(part.state, p.dim)))
    title = Text(part.title, Style(color=p.faint if part.state is PartState.DONE else p.fg))
    who = who_has_it(part, you) if part.state is not PartState.DONE else None
    grid = Table.grid(expand=True, padding=(0, 1), pad_edge=False)
    grid.add_column(no_wrap=True)
    grid.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    grid.add_column(justify="right", no_wrap=True)
    grid.add_row(mark, title, Text(who or "", Style(color=p.accent2)))
    return grid


def _moved(part: Part) -> datetime | None:
    return (part.latest.at if part.latest else None) or part.updated_at
