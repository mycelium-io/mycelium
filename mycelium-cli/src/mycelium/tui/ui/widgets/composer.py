# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where the person writes: a draft between two hairlines.

It grows with what's written up to a third of the window
(:func:`...state.draft.cap`), then scrolls inside itself, and its hairlines say
what's out of sight and how to get the whole draft into ``$EDITOR``.

Typing ``@``, ``[[`` or ``/`` lists what it could be above the draft: a member,
a memory or a skill (:class:`.CompletionList`, :mod:`...state.completion`).
While that list is open, tab or enter puts the lit one in, the arrows move
through it and esc closes it; closed, every one of those keys does what it
always does, so the list never takes enter from a send.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from textual import events, on
from textual.actions import SkipAction
from textual.containers import Horizontal, Vertical
from textual.widgets import Static, TextArea

from mycelium import mentions
from mycelium.tui import keymap
from mycelium.tui.state import draft
from mycelium.tui.state.completion import mentions as mention_offers
from mycelium.tui.state.completion import references
from mycelium.tui.state.completion.typing import put, typing_at
from mycelium.tui.state.memory import Listing, Skill
from mycelium.tui.ui import intents
from mycelium.tui.ui.widgets.completions import CompletionList

if TYPE_CHECKING:
    from collections.abc import Mapping

    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.message import Message

    from mycelium.tui.state.completion.typing import Kind, Offer, Typing
    from mycelium.tui.state.model import Episode, Handle, Member, RoomName


class Draft(TextArea):
    """What's being written."""

    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.DRAFT)

    def __init__(self) -> None:
        super().__init__(
            id="draft", soft_wrap=True, show_line_numbers=False, highlight_cursor_line=False
        )

    async def _on_key(self, event: events.Key) -> None:
        # `?` in an empty draft shows the keys; anywhere else it's a question mark.
        if event.character == "?" and not self.text:
            event.stop()
            event.prevent_default()
            self.post_message(intents.ShowKeys())
            return
        await super()._on_key(event)

    @property
    def completions(self) -> CompletionList:
        return self.query_ancestor(Composer).completions

    def action_send(self) -> None:
        if self.completions.open:
            self.action_complete()
            return
        if self.text.strip():
            self.post_message(intents.Send(self.text))

    def action_complete(self) -> None:
        """Put the lit offer in, in place of what's typed of it."""
        listed = self.completions
        offer, typing = listed.picked(), listed.typing
        if offer is None or typing is None:
            raise SkipAction
        text, cursor = put(self.text, typing, offer)
        # What took its place: the new text, less what follows it.
        unchanged = len(self.text) - typing.end
        inserted = text[typing.start : len(text) - unchanged]
        old = partial(_location, self.text)
        self.replace(inserted, old(typing.start), old(typing.end))
        self.move_cursor(_location(text, cursor))
        listed.close()

    def action_offer(self, step: int) -> None:
        """Move through the list, open; closed, the arrows move the cursor,
        as the text area's own keys (which these take the place of) do."""
        if self.completions.open:
            self.completions.move(step)
        elif step < 0:
            self.action_cursor_up()
        else:
            self.action_cursor_down()

    def on_blur(self) -> None:
        # Writing elsewhere, the list is in the way; back here, typing opens it.
        self.completions.close()

    def action_dismiss(self) -> None:
        if not self.completions.open:
            raise SkipAction
        self.completions.dismiss()

    def action_newline(self) -> None:
        self.insert("\n")

    def action_to_timeline(self) -> None:
        self.post_message(intents.FocusTimeline())

    def action_edit(self) -> None:
        """Write the draft in the person's editor (:func:`...state.draft.editor`),
        the TUI set aside meanwhile; with none, say how to choose one."""
        editor = draft.editor(os.environ, lambda name: shutil.which(name) is not None)
        if editor is None:
            self.post_message(intents.Say(draft.NO_EDITOR))
            return
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
            f.write(self.text)
            path = Path(f.name)
        try:
            with self.app.suspend():
                subprocess.run([*shlex.split(editor), str(path)], check=False)  # noqa: S603 - the person's own editor
            self.text = path.read_text(encoding="utf-8").rstrip("\n")
            self.move_cursor(self.document.end)
        finally:
            path.unlink(missing_ok=True)


class Composer(Vertical):
    def __init__(self, *, id: str | None = None) -> None:  # noqa: A002 - Textual's name
        super().__init__(id=id)
        #: The room's members and who's writing, as the app last drew them:
        #: whom a mention can name.
        self.members: Mapping[Handle, Member] = {}
        self.you: Handle | None = None
        #: The room and thread being written in, None for the room's channel.
        self.room: RoomName | None = None
        self.episode: Episode | None = None
        #: How many the groups reach here, once read, and for which thread.
        self.reach: tuple[Episode | None, mention_offers.Reach] | None = None
        #: The room's memories and skills, once read: what ``[[`` and ``/`` offer.
        self.memories: list[Listing] = []
        self.skills: list[Skill] = []
        #: What the list last opened on and asked the hub for: asked once
        #: each time the list opens, not on every key.
        self.asked: tuple[Kind, Episode | None, int] | None = None

    def compose(self) -> ComposeResult:
        yield CompletionList()
        with Horizontal():
            yield Static(">", id="prompt")
            yield Draft()

    @property
    def draft(self) -> Draft:
        return self.query_one(Draft)

    @property
    def completions(self) -> CompletionList:
        return self.query_one(CompletionList)

    def know(
        self,
        room: RoomName,
        members: Mapping[Handle, Member],
        you: Handle | None,
        episode: Episode | None,
    ) -> None:
        """Where the person is writing: the room, its members, who's writing,
        and in which thread (None for the room's channel). Another room's
        memories and skills aren't this one's."""
        if room != self.room:
            self.memories, self.skills, self.reach = [], [], None
        self.room, self.members, self.you, self.episode = room, members, you, episode

    def reached(self, episode: Episode | None, reach: mention_offers.Reach) -> None:
        """How many the groups reach in ``episode``, read: the list says so."""
        self.reach = (episode, reach)
        self.offer()

    def listed_memories(self, room: RoomName, found: list[Listing]) -> None:
        """The room's memories, read: ``[[`` offers them. An answer for a room
        no longer open is dropped."""
        if room == self.room:
            self.memories = found
            self.offer()

    def listed_skills(self, room: RoomName, found: list[Skill]) -> None:
        """The room's skills, read: ``/`` offers them."""
        if room == self.room:
            self.skills = found
            self.offer()

    def on_mount(self) -> None:
        self.fit(self.app.size.height)

    def fit(self, height: int) -> None:
        """Size the draft for a window ``height`` rows tall."""
        self.draft.styles.max_height = draft.cap(height)
        self.call_after_refresh(self.update_rules)

    def take(self, text: str) -> None:
        """Put ``text`` in the draft: a send that didn't go, handed back."""
        self.draft.text = text
        self.draft.move_cursor(self.draft.document.end)

    def clear(self) -> None:
        self.draft.text = ""

    @on(TextArea.Changed)
    @on(TextArea.SelectionChanged)
    def changed(self) -> None:
        # The draft scrolls to its cursor on the next refresh; count then.
        self.call_after_refresh(self.update_rules)
        self.offer()

    def offer(self) -> None:
        """List what's being typed at the cursor could be, if anything is."""
        text = self.draft
        typing = None
        if text.selection.is_empty:
            typing = typing_at(text.text, _index(text.text, text.cursor_location))
        if typing is None:
            self.asked = None
            self.completions.offer(None, [], self.app.palette)  # ty: ignore[unresolved-attribute]
            return
        found, ask = self._offers(typing)
        here = (typing.kind, self.episode, typing.start)
        if ask is not None and self.asked != here:
            self.asked = here
            self.post_message(ask)
        self.completions.offer(typing, found, self.app.palette)  # ty: ignore[unresolved-attribute]

    def _offers(self, typing: Typing) -> tuple[list[Offer], Message | None]:
        """What ``typing`` could be, and what to ask the hub to say more."""
        match typing.kind:
            case "mention":
                reach = self.reach[1] if self.reach and self.reach[0] == self.episode else None
                found = mention_offers.offered(
                    typing, self.members, self.you, in_task=self.episode is not None, reach=reach
                )
                groups = any(o.id in mentions.GROUPS for o in found)
                return found, intents.CountReach(self.episode) if groups else None
            case "memory":
                return references.memories(typing, self.memories), intents.ListMemories()
            case "skill":
                return references.skills(typing, self.skills), intents.ListSkills()

    def update_rules(self) -> None:
        text = self.draft
        cap = text.styles.max_height
        lines = text.document.line_count
        said = draft.rules(
            lines,
            round(text.scroll_offset.y),
            capped=cap is not None and lines > cap.value,
        )
        self.border_title = said.top
        self.border_subtitle = said.bottom


def _index(text: str, location: tuple[int, int]) -> int:
    """The offset in ``text`` of a (row, column) location in it."""
    row, column = location
    return sum(len(line) + 1 for line in text.split("\n")[:row]) + column


def _location(text: str, index: int) -> tuple[int, int]:
    """The (row, column) location of an offset in ``text``."""
    before = text[:index]
    return before.count("\n"), len(before) - (before.rfind("\n") + 1)
