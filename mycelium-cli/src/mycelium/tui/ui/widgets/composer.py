# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Where the person writes: a draft between two hairlines.

It grows with what's written up to a third of the window
(:func:`...state.draft.cap`), then scrolls inside itself, and its hairlines say
what's out of sight and how to get the whole draft into ``$EDITOR``.

Typing ``@``, ``[[`` or ``/`` lists what it could be above the draft: a member,
a memory, or a command or a skill (:class:`.CompletionList`,
:mod:`...state.completion`). While that list is open with a row lit, tab or
enter puts it in, the arrows move through it and esc closes it; closed, every
one of those keys does what it always does, so the list never takes enter
from a send.

A command being typed (:mod:`...state.commands`) has its signature drawn over
the draft, the argument at the cursor lit, and that argument's values listed
as it's typed.

While the list is open, the rest of its lit row shows faint after the cursor,
as a ghost (:mod:`...state.completion.ghost`): ``@`` with ``@lead`` lit shows
``lead``. It follows the arrows, and it's never part of the draft: tab or
enter puts the offer in, as without it.

From the ``@`` list, the key that picks a member picks the mention's form
too: shift+enter ``@!name``, which interrupts, and ctrl+enter (or cmd+enter,
where the terminal reports it) ``@~name``, which wakes no one. A terminal
tells those keys from enter only with the kitty keyboard protocol, so until
one has arrived the list's foot says to type ``@!`` or ``@~`` instead.

Each ``@mention`` of a member is marked in the draft as the chat will draw it
once it's sent (:mod:`...state.mentioned`), so a name that's no one here, or
one inside code, shows as plain text before it goes.
"""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING, ClassVar

from textual import events, on
from textual.actions import SkipAction
from textual.containers import Horizontal, Vertical
from textual.widgets import OptionList, Static, TextArea
from textual.widgets.text_area import TextAreaTheme

from mycelium.mentions import MODES
from mycelium.tui import keymap
from mycelium.tui.render.markdown import mention_style
from mycelium.tui.render.signature import signature
from mycelium.tui.state import draft
from mycelium.tui.state.commands import signatures
from mycelium.tui.state.completion import mentions as mention_offers
from mycelium.tui.state.completion import offering
from mycelium.tui.state.completion.ghost import rest
from mycelium.tui.state.completion.mentions import in_form
from mycelium.tui.state.completion.typing import put, typing_at
from mycelium.tui.state.memory import Listing, Skill
from mycelium.tui.state.mentioned import marks
from mycelium.tui.ui import editing, intents
from mycelium.tui.ui.widgets.completions import CompletionList, mention_keys
from mycelium.tui.ui.widgets.ghosted import GhostedTextArea

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping

    from rich.style import Style
    from textual.app import ComposeResult
    from textual.binding import BindingType
    from textual.message import Message

    from mycelium.tui.state.commands.machines import Runner
    from mycelium.tui.state.completion.mentions import Form
    from mycelium.tui.state.completion.typing import Kind
    from mycelium.tui.state.model import Episode, Handle, Member, RoomName


class Draft(GhostedTextArea):
    """What's being written."""

    BINDINGS: ClassVar[list[BindingType]] = keymap.bindings(keymap.Where.DRAFT)
    #: Whom a mention can name here: the room's members. Set on the class
    #: too, as the text area builds its highlights before ``__init__`` ends.
    members: Collection[str] = ()

    def __init__(self) -> None:
        super().__init__(
            id="draft", soft_wrap=True, show_line_numbers=False, highlight_cursor_line=False
        )
        #: How each form of mention is drawn, in the palette shown: the
        #: draft's own theme holds this, so a change of palette reaches it.
        self.mention_styles: dict[str, Style] = {}

    def on_mount(self) -> None:
        self.register_theme(TextAreaTheme(name=_THEME, syntax_styles=self.mention_styles))
        self.style_mentions()
        self.theme = _THEME

    def know_members(self, members: Collection[str]) -> None:
        """The room's members, as the app last read them: mark mentions of them."""
        if set(members) != set(self.members):
            self.members = tuple(members)
            self._build_highlight_map()
            self.refresh()

    def style_mentions(self) -> None:
        palette = self.app.palette  # ty: ignore[unresolved-attribute]
        for mode in MODES.values():
            self.mention_styles[_highlight(mode)] = mention_style(mode, palette)

    def _app_theme_changed(self) -> None:
        # Light or dark: the mentions take the palette now shown.
        self.style_mentions()
        super()._app_theme_changed()

    def _build_highlight_map(self) -> None:
        # The text area's own (none: the draft has no language), then the
        # mentions. It's rebuilt on every edit, and when the members change.
        super()._build_highlight_map()
        for mark in marks(self.text, self.members):
            self._highlights[mark.row].append((mark.start, mark.end, _highlight(mark.mode)))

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

    def cursor_changed(self) -> None:
        # Right after an edit or a move, before anything's drawn: what's being
        # typed now, its list, and its ghost.
        composer = next((a for a in self.ancestors if isinstance(a, Composer)), None)
        if composer is not None and composer.is_mounted:
            composer.offer()
        else:
            super().cursor_changed()

    def action_send(self) -> None:
        if self.completions.picked() is not None:
            self.action_complete()
            return
        if self.text.strip():
            self.post_message(intents.Send(self.text))

    def action_complete(self, form: Form | None = None) -> None:
        """Put the lit offer in, in place of what's typed of it; with none
        lit, the first. From the ``@`` list, it goes in as a mention of
        ``form``, given one."""
        listed = self.completions
        if listed.open and listed.picked() is None:
            listed.move(1)
        offer, typing = listed.picked(), listed.typing
        if offer is None or typing is None:
            raise SkipAction
        if form is not None:
            offer = in_form(offer, form)
        text, cursor = put(self.text, typing, offer)
        # What took its place: the new text, less what follows it.
        unchanged = len(self.text) - typing.end
        inserted = text[typing.start : len(text) - unchanged]
        old = partial(_location, self.text)
        # The list follows: what's typed after the pick is offered afresh, like
        # a command's next argument, and nothing closes it.
        self.replace(inserted, old(typing.start), old(typing.end))
        self.move_cursor(_location(text, cursor))

    def action_complete_as(self, form: Form) -> None:
        """Shift+enter or ctrl+enter: from the ``@`` list, the lit one as a
        mention of ``form``. Anywhere else, shift+enter is a new line, as it
        always was, and ctrl+enter is nothing."""
        # Only the kitty keyboard protocol tells these from enter: this
        # terminal does, so the list needn't say what to do if it couldn't.
        self.query_ancestor(Composer).told_apart = True
        listed = self.completions
        if listed.open and listed.typing is not None and listed.typing.kind == "mention":
            self.action_complete(form)
        elif form == "interrupt":
            self.action_newline()
        else:
            raise SkipAction

    def action_offer(self, step: int) -> None:
        """Move through the list, open; closed, the arrows move the cursor,
        as the text area's own keys (which these take the place of) do, and
        up from the draft's top line goes up into the chat, as a shell's up
        goes back through what came before."""
        if self.completions.open:
            self.completions.move(step)
        elif step < 0 and self.navigator.is_first_wrapped_line(self.cursor_location):
            self.action_to_timeline()
        elif step < 0:
            self.action_cursor_up()
        else:
            self.action_cursor_down()

    def on_blur(self) -> None:
        # Writing elsewhere, the list is in the way; back here, typing opens it.
        # (The ghost goes too: GhostedTextArea.)
        self.completions.close()

    def action_dismiss(self) -> None:
        if not self.completions.open:
            raise SkipAction
        self.completions.dismiss()
        self.show_ghost("")

    def action_newline(self) -> None:
        self.insert("\n")

    def action_right(self) -> None:
        """→ moves along the draft, and from its very end into the peek
        beside the chat, when one is open."""
        at_end = self.cursor_location == self.document.end
        if at_end and not self.selected_text and not self.completions.open:
            self.post_message(intents.FocusPeek(from_messages=False))
        else:
            self.action_cursor_right()

    def action_to_timeline(self) -> None:
        self.post_message(intents.FocusTimeline())

    def action_edit(self) -> None:
        """Write the draft in the person's editor; with none, say how to
        choose one."""
        written = editing.edit(self.app, self.text)
        if written is None:
            self.post_message(intents.Say(draft.NO_EDITOR))
            return
        self.text = written
        self.move_cursor(self.document.end)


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
        self.memories_read = False
        self.skills: list[Skill] = []
        #: The person's own connected machines, once read: what ``/agent`` offers.
        self.machines: list[Runner] = []
        #: What the list last opened on and asked the hub for: asked once
        #: each time the list opens, not on every key.
        self.asked: tuple[Kind, Episode | None, int] | None = None
        #: Whether this terminal has sent shift+enter or ctrl+enter as such,
        #: rather than as enter: the ``@`` list then names only the keys.
        self.told_apart = False

    def compose(self) -> ComposeResult:
        yield CompletionList()
        yield Static(id="signature", markup=False)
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
            self.memories_read = False
        self.room, self.members, self.you, self.episode = room, members, you, episode
        self.draft.know_members(members)

    def reached(self, episode: Episode | None, reach: mention_offers.Reach) -> None:
        """How many the groups reach in ``episode``, read: the list says so."""
        self.reach = (episode, reach)
        self.offer()

    def listed_memories(self, room: RoomName, found: list[Listing]) -> None:
        """The room's memories, read: ``[[`` offers them. An answer for a room
        no longer open is dropped."""
        if room == self.room:
            self.memories, self.memories_read = found, True
            self.offer()

    def versions(self) -> dict[str, int] | None:
        """Each listed memory's version, as ``/memory`` was shown it; None
        before the list has been read."""
        if not self.memories_read:
            return None
        return {m.key: m.version for m in self.memories if m.version is not None}

    def listed_skills(self, room: RoomName, found: list[Skill]) -> None:
        """The room's skills, read: ``/`` offers them."""
        if room == self.room:
            self.skills = found
            self.offer()

    def listed_machines(self, found: list[Runner]) -> None:
        """The person's machines, read: ``/agent`` offers them and what they start."""
        self.machines = found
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
        # What's typed is offered for as it changes (Draft.cursor_changed).
        self.call_after_refresh(self.update_rules)

    @on(OptionList.OptionHighlighted)
    def lit(self) -> None:
        # A row lit by the arrows or the mouse: the ghost follows it.
        self.follow_lit()

    def offer(self) -> None:
        """List what's being typed at the cursor could be, if anything is,
        and draw the signature of a command being typed."""
        text = self.draft
        palette = self.app.palette  # ty: ignore[unresolved-attribute]
        cursor = _index(text.text, text.cursor_location)
        self.sign(signatures.parse(text.text, cursor))
        typing = None
        if text.selection.is_empty:
            typing = typing_at(text.text, cursor)
        if typing is None:
            self.asked = None
            self.completions.offer(None, [], palette)
            self.follow_lit()
            return
        reach = self.reach[1] if self.reach and self.reach[0] == self.episode else None
        known = offering.Known(
            members=self.members,
            you=self.you,
            episode=self.episode,
            reach=reach,
            memories=self.memories,
            skills=self.skills,
            machines=self.machines,
        )
        offered = offering.offering(text.text, cursor, typing, known)
        here = (typing.kind, self.episode, typing.start)
        if offered.ask is not None and self.asked != here:
            self.asked = here
            self.post_message(self._ask(offered.ask))
        foot = mention_keys(palette, told_apart=self.told_apart) if typing.kind == "mention" else []
        self.completions.offer(typing, offered.found, palette, lit=offered.lit, foot=foot)
        self.follow_lit()

    def follow_lit(self) -> None:
        """Show the rest of the list's lit row after the cursor, faint; with
        the list closed or nothing lit, nothing."""
        listed, text = self.completions, self.draft
        typing = listed.typing
        if typing is None:
            text.show_ghost("")
            return
        cursor = _index(text.text, text.cursor_location)
        text.show_ghost(rest(text.text, cursor, typing, listed.picked()))

    def _ask(self, ask: offering.Ask) -> Message:
        match ask:
            case "reach":
                return intents.CountReach(self.episode)
            case "memories":
                return intents.ListMemories()
            case "skills":
                return intents.ListSkills()
            case "machines":
                return intents.ListMachines()

    def sign(self, parsed: signatures.Parsed | None) -> None:
        """Draw ``parsed``'s signature over the draft, or nothing for a message."""
        shown = self.query_one("#signature", Static)
        shown.display = parsed is not None
        if parsed is not None:
            shown.update(signature(parsed, self.app.palette))  # ty: ignore[unresolved-attribute]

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


#: The draft's theme: the plain one the CSS styles, with the mentions' styles.
_THEME = "mycelium-draft"


def _highlight(mode: str) -> str:
    """What the text area calls a mention in ``mode`` among its highlights."""
    return f"mention.{mode}"


def _index(text: str, location: tuple[int, int]) -> int:
    """The offset in ``text`` of a (row, column) location in it."""
    row, column = location
    return sum(len(line) + 1 for line in text.split("\n")[:row]) + column


def _location(text: str, index: int) -> tuple[int, int]:
    """The (row, column) location of an offset in ``text``."""
    before = text[:index]
    return before.count("\n"), len(before) - (before.rfind("\n") + 1)
