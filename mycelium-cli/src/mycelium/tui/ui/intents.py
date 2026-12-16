# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What a widget asks the app to do.

Widgets don't call the app or touch the room's state: they post one of these,
it bubbles up to the app (:mod:`mycelium.tui.app`), and the app does it and
redraws. A widget can then be tested by the intents it posts.
"""

from __future__ import annotations

from textual.message import Message

from mycelium.tui.state.links import Reference, WebLink
from mycelium.tui.state.model import Episode, Handle, MemoryKey, MessageId
from mycelium.tui.state.timeline import MessageRow, NoticeRow, RaisedRow, SavedRow


class OpenThread(Message):
    def __init__(self, episode: Episode) -> None:
        super().__init__()
        self.episode = episode


class OpenMessageMenu(Message):
    """Enter on a message: what it points at, and what can be done with it."""

    def __init__(self, row: MessageRow, *, folded: bool | None) -> None:
        super().__init__()
        self.row = row
        #: Whether it's folded now; None for one too short to fold.
        self.folded = folded


class OpenStatusMenu(Message):
    """Enter on a status line: a notice, a memory saved, or a line the room
    raised."""

    def __init__(self, row: NoticeRow | RaisedRow | SavedRow) -> None:
        super().__init__()
        self.row = row


class ShowMessage(Message):
    """The chat's cursor on a message in the room's channel."""

    def __init__(self, message: MessageId) -> None:
        super().__init__()
        self.message = message


class ChooseMember(Message):
    """Someone in the agents peek was chosen: what can be done with them."""

    def __init__(self, handle: Handle) -> None:
        super().__init__()
        self.handle = handle


class ChooseLink(Message):
    """A link or a reference in the links peek was chosen."""

    def __init__(self, link: WebLink | Reference) -> None:
        super().__init__()
        self.link = link


class ChooseSchedule(Message):
    """A schedule in the schedules peek was chosen."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name


class ChooseBlock(Message):
    """A block on a memory's page was chosen, by its fence's text."""

    def __init__(self, block: str) -> None:
        super().__init__()
        self.block = block


class Send(Message):
    """The person sent what they wrote."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text


class FocusDraft(Message):
    """Go back to writing, with what was typed, if anything."""

    def __init__(self, typed: str = "") -> None:
        super().__init__()
        self.typed = typed


class GoBack(Message):
    """Esc on a message the app landed on (from find, search or a link): back
    where the view says esc goes, out of a thread to the room, not only out
    of the chat into the draft."""


class CountReach(Message):
    """Ask how many ``@here`` and ``@all`` reach in ``episode`` (the room's
    channel without one), for the mention list to say."""

    def __init__(self, episode: str | None) -> None:
        super().__init__()
        self.episode = episode


class ListMemories(Message):
    """Read the room's memories, for ``[[`` to offer."""


class ListSkills(Message):
    """Read the room's skills, for ``/`` to offer."""


class ListMachines(Message):
    """Read the person's own machines, for ``/agent`` to offer."""


class Say(Message):
    """Say ``said`` on the problem line: something a key couldn't do."""

    def __init__(self, said: str) -> None:
        super().__init__()
        self.said = said


class FocusTimeline(Message):
    """Move through the chat, from its newest row."""


class FocusPeek(Message):
    """Move into the peek beside the chat (→), when one is open."""

    def __init__(self, *, from_messages: bool) -> None:
        super().__init__()
        #: Whether → was pressed on the chat's messages rather than in the
        #: draft: ← comes back to the same place.
        self.from_messages = from_messages


class FocusChat(Message):
    """Back from the peek to the chat (←), where → left it."""


class ShowKeys(Message):
    """Show every key."""


class ClosePeek(Message):
    """Close the peek beside the chat."""


class OpenMemory(Message):
    """Show a memory's page in the peek."""

    def __init__(self, key: MemoryKey) -> None:
        super().__init__()
        self.key = key


class LinkInDraft(Message):
    """Put a ``[[link]]`` to a memory into the draft."""

    def __init__(self, key: MemoryKey) -> None:
        super().__init__()
        self.key = key
