# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where the person writes: a draft between two hairlines.

It grows with what's written up to a third of the window
(:func:`...state.draft.cap`), then scrolls inside itself, and its hairlines say
what's out of sight and how to get the whole draft into ``$EDITOR``.
"""

from __future__ import annotations

import os
import shlex
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from textual import events, on
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Static, TextArea

from mycelium.tui import keymap
from mycelium.tui.state import draft
from mycelium.tui.ui import intents

if TYPE_CHECKING:
    from textual.app import ComposeResult
    from textual.binding import BindingType


#: What a key does when the draft is empty: the app's, not a character.
EMPTY_DRAFT_KEYS: dict[str, type[Message]] = {"?": intents.ShowKeys, "/": intents.Search}


class Draft(TextArea):
    """What's being written."""

    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.DRAFT)

    def __init__(self) -> None:
        super().__init__(
            id="draft", soft_wrap=True, show_line_numbers=False, highlight_cursor_line=False
        )

    async def _on_key(self, event: events.Key) -> None:
        # In an empty draft, `?` shows the keys and `/` searches; anywhere
        # else they're a question mark and a slash.
        if event.character in EMPTY_DRAFT_KEYS and not self.text:
            event.stop()
            event.prevent_default()
            self.post_message(EMPTY_DRAFT_KEYS[event.character]())
            return
        await super()._on_key(event)

    def action_send(self) -> None:
        if self.text.strip():
            self.post_message(intents.Send(self.text))

    def action_newline(self) -> None:
        self.insert("\n")

    def action_to_timeline(self) -> None:
        self.post_message(intents.FocusTimeline())

    def action_edit(self) -> None:
        """Write the draft in ``$VISUAL`` or ``$EDITOR``, the TUI set aside meanwhile."""
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi"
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
    def compose(self) -> ComposeResult:
        with Horizontal():
            yield Static(">", id="prompt")
            yield Draft()

    @property
    def draft(self) -> Draft:
        return self.query_one(Draft)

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
