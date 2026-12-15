# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A text area that can show faint text right after its cursor that isn't
part of its text: not sent, not copied, not undone, not counted.

Textual's text area draws its ``suggestion`` there, but wraps each line as
if it weren't: a ghost that runs past the edge is cut off, and text after it
on the line is pushed out of place. Here the wrap reads each line with the
ghost in it, so the ghost wraps as typed text would and the draft grows by a
row when it needs one. Only the wrap sees it: moving the cursor still reads
the text as it is.

Textual's → puts the suggestion in. Here → moves the cursor, as it always
does; what puts an offer in is the composer's own tab and enter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, overload

from textual.document._document import DocumentBase
from textual.widgets import TextArea

if TYPE_CHECKING:
    from textual.document._document import EditResult, Location, Newline
    from textual.geometry import Size
    from textual.widgets.text_area import Selection


class GhostedTextArea(TextArea):
    """A text area with a ghost: :meth:`show_ghost` sets it at the cursor,
    and :meth:`cursor_changed` says what it is after each edit and move."""

    #: Where the ghost stands and what it says, while there's one.
    ghost: tuple[Location, str] | None = None

    def show_ghost(self, text: str) -> None:
        """Show ``text`` faint at the cursor; ``""`` shows none."""
        ghost = (self.cursor_location, text) if text else None
        if self.suggestion != text:
            self.suggestion = text
        if ghost == self.ghost:
            return
        self.ghost = ghost
        # Wrapped again, with the ghost in its line, or without one.
        self._rewrap_and_refresh_virtual_size()
        if self.is_mounted:
            self.scroll_cursor_visible()
        self.refresh()

    def _watch_selection(self, previous_selection: Selection, selection: Selection) -> None:
        # Every edit sets the selection too, moved or not, so this follows
        # each edit as well as each move, before anything's drawn.
        super()._watch_selection(previous_selection, selection)
        self.cursor_changed()

    def cursor_changed(self) -> None:
        """What's at the cursor has changed, by an edit or a move: say what
        the ghost is now. A ghost is for where it was set, so here it goes."""
        self.show_ghost("")

    def _set_document(self, text: str, language: str | None) -> None:
        self.ghost = None
        super()._set_document(text, language)
        self.wrapped_document.document = _Ghosted(self.document, self)
        self._rewrap_and_refresh_virtual_size()

    def action_cursor_right(self, select: bool = False) -> None:  # noqa: FBT001, FBT002 - Textual's
        self.show_ghost("")
        super().action_cursor_right(select)

    def on_blur(self) -> None:
        self.show_ghost("")


class _Ghosted(DocumentBase):
    """A text area's document as its wrap sees it: the ghost's line with the
    ghost in it. Everything else reads the document itself."""

    def __init__(self, document: DocumentBase, area: GhostedTextArea) -> None:
        self.document, self.area = document, area

    def get_line(self, index: int) -> str:
        line = self.document.get_line(index)
        ghost = self.area.ghost
        if ghost is None:
            return line
        (row, column), text = ghost
        if row != index or column > len(line):
            return line
        return line[:column] + text + line[column:]

    @property
    def lines(self) -> list[str]:
        return [self.get_line(i) for i in range(self.document.line_count)]

    @overload
    def __getitem__(self, line_index: int) -> str: ...
    @overload
    def __getitem__(self, line_index: slice) -> list[str]: ...
    def __getitem__(self, line_index: int | slice) -> str | list[str]:
        if isinstance(line_index, slice):
            return self.lines[line_index]
        return self.get_line(line_index)

    # The rest is the document's own.

    def replace_range(self, start: Location, end: Location, text: str) -> EditResult:
        return self.document.replace_range(start, end, text)

    @property
    def text(self) -> str:
        return self.document.text

    @property
    def newline(self) -> Newline:
        return self.document.newline

    def get_text_range(self, start: Location, end: Location) -> str:
        return self.document.get_text_range(start, end)

    def get_size(self, indent_width: int) -> Size:
        return self.document.get_size(indent_width)

    @property
    def line_count(self) -> int:
        return self.document.line_count

    @property
    def start(self) -> Location:
        return self.document.start

    @property
    def end(self) -> Location:
        return self.document.end
