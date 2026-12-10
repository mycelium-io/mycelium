# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where the person writes: a draft between two hairlines.

It grows with what's written up to a third of the window
(:func:`...state.draft.cap`), then scrolls inside itself, and its hairlines say
what's out of sight and how to get the whole draft into ``$EDITOR``.

Typing a mention lists who it could be above the draft (:class:`.MentionList`,
:mod:`...state.mentioning`). While that list is open, tab or enter puts the lit
one in, the arrows move through it and esc closes it; closed, every one of
those keys does what it always does, so the list never takes enter from a send.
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

from mycelium.tui import keymap
from mycelium.tui.state import draft, mentioning
from mycelium.tui.ui import intents
from mycelium.tui.ui.widgets.mentions import MentionList

if TYPE_CHECKING:
    from collections.abc import Mapping

    from textual.app import ComposeResult
    from textual.binding import BindingType

    from mycelium.tui.state.model import Handle, Member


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
    def mentions(self) -> MentionList:
        return self.query_ancestor(Composer).mentions

    def action_send(self) -> None:
        if self.mentions.open:
            self.action_complete()
            return
        if self.text.strip():
            self.post_message(intents.Send(self.text))

    def action_complete(self) -> None:
        """Put the lit mention in, in place of what's typed of it."""
        listed = self.mentions
        offer, typing = listed.picked(), listed.typing
        if offer is None or typing is None:
            raise SkipAction
        text, cursor = mentioning.put(self.text, typing, offer)
        # What took the mention's place: the new text, less what follows it.
        unchanged = len(self.text) - typing.end
        inserted = text[typing.start : len(text) - unchanged]
        old = partial(_location, self.text)
        self.replace(inserted, old(typing.start), old(typing.end))
        self.move_cursor(_location(text, cursor))
        listed.close()

    def action_offer(self, step: int) -> None:
        """Move through the list, open; closed, the arrows move the cursor,
        as the text area's own keys (which these take the place of) do."""
        if self.mentions.open:
            self.mentions.move(step)
        elif step < 0:
            self.action_cursor_up()
        else:
            self.action_cursor_down()

    def on_blur(self) -> None:
        # Writing elsewhere, the list is in the way; back here, typing opens it.
        self.mentions.close()

    def action_dismiss(self) -> None:
        if not self.mentions.open:
            raise SkipAction
        self.mentions.dismiss()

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

    def compose(self) -> ComposeResult:
        yield MentionList()
        with Horizontal():
            yield Static(">", id="prompt")
            yield Draft()

    @property
    def draft(self) -> Draft:
        return self.query_one(Draft)

    @property
    def mentions(self) -> MentionList:
        return self.query_one(MentionList)

    def know(self, members: Mapping[Handle, Member], you: Handle | None) -> None:
        """Whom a mention can name: the room's members, and who's writing."""
        self.members, self.you = members, you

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
        """List who the mention at the cursor could be, if one's being typed."""
        text = self.draft
        typing = None
        if text.selection.is_empty:
            cursor = _index(text.text, text.cursor_location)
            typing = mentioning.typing_at(text.text, cursor)
        found = mentioning.offered(typing, self.members, self.you) if typing else []
        self.mentions.offer(typing, found, self.app.palette)  # ty: ignore[unresolved-attribute]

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
