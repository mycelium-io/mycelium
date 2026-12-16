# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What enter on a status line offers: a notice that the board moved (a task
filed, claimed, resolved, a pull request changed) or a line the room raised
(someone joined, a negotiation agreed), or a memory saved. Like a message's menu
(:mod:`.message_menu`), where it points first, then what can be done.

A notice points at its pull request, which opens in the browser as the app's
link on that line does; at the task's page; and at whoever it's about. Its
thread opens with ``t``, as the app opens it from the line, and a pull
request's address can be copied. A raised line points at whoever raised it
and anyone its text mentions; a memory's line, at the memory and who saved it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mycelium.tui.state.links import host_of
from mycelium.tui.state.message_menu import Act, Action, Points, Target, targets

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mycelium.tui.state.model import Handle, Notice, Raised, Saved

#: The notices that aren't about a task, so their key isn't a task's page:
#: a thread's floor (its short id) and a check on a message
#: (``notice.subkinds`` in ``contracts/message-wire.json``).
NOT_ABOUT_A_TASK = frozenset({"floor", "check"})

#: The status lines' own actions, beside a message's.
OPEN_THREAD = Action(Act.THREAD, "Open the thread", "t")
COPY_LINK = Action(Act.COPY_LINK, "Copy the link", "c")


def notice_targets(notice: Notice) -> list[Target]:
    """Where a notice points: its pull request, its task's page, then the
    people it names (who did it, who it's for)."""
    out: list[Target] = []
    if notice.url:
        upstream = notice.subkind == "upstream"
        out.append(
            Target(
                Points.WEB,
                notice.url,
                notice.ref or host_of(notice.url) or notice.url,
                "",
                "pull request" if upstream else host_of(notice.url) or "link",
            )
        )
    if notice.subkind not in NOT_ABOUT_A_TASK:
        out.append(Target(Points.MEMORY, notice.key, notice.title or notice.key, "", "task"))
    out += _people((notice.by, notice.for_))
    return out


def notice_actions(notice: Notice) -> list[Action]:
    """Its thread, when it has one, and copying its link, when it has one."""
    out = [OPEN_THREAD] if notice.episode is not None else []
    if notice.url:
        out.append(COPY_LINK)
    return out


def raised_targets(raised: Raised) -> list[Target]:
    """Whoever raised the line, then anyone else its text names."""
    out = _people((raised.sender,))
    seen = {t.value for t in out}
    for target in targets(raised.text):
        if target.points is not Points.MEMBER or target.value not in seen:
            seen.add(target.value)
            out.append(target)
    return out


def saved_targets(saved: Saved) -> list[Target]:
    """The memory, then whoever saved it."""
    memory = Target(Points.MEMORY, saved.key, saved.title or saved.key, "", "memory")
    return [memory, *_people((saved.by,))]


def raised_actions(raised: Raised) -> list[Action]:
    return [OPEN_THREAD] if raised.episode is not None else []


def _people(handles: Iterable[Handle | None]) -> list[Target]:
    """A member's line for each handle, once each; never the hub's own ``system``."""
    out: list[Target] = []
    for handle in handles:
        if handle and handle != "system" and handle not in {t.value for t in out}:
            out.append(Target(Points.MEMBER, handle, f"@{handle}", "", "member"))
    return out
