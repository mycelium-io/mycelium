# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A message's markdown, drawn for the terminal the way the app draws it.

The app renders with GFM and single newlines as line breaks
(`components/markdown-content.tsx`), then turns the room's own tokens into
chips (:mod:`.tokens`). This does the same with markdown-it, which Rich
already depends on, and returns Rich renderables.

A mermaid block is drawn as the code it is, and an image as a chip with its
name: a terminal can't draw either faithfully everywhere. A
``mycelium-render`` fence is drawn as the block ``memory set`` froze for it
(:mod:`.blocks`), or as its source with a note while it has none.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode
from rich import box
from rich.console import Group, JustifyMethod, RenderableType
from rich.style import Style
from rich.syntax import Syntax
from rich.table import Table
from rich.text import Text

from mycelium.tui.render import tokens
from mycelium.tui.render.blocks import draw as frozen
from mycelium.tui.render.blocks import frame
from mycelium.tui.render.blocks import interactive as acted_on
from mycelium.tui.render.palette import Palette
from mycelium.tui.render.pieces import Filled, Prefixed, Rule
from mycelium.tui.state.blocks.interactive import FENCES, Acted, interactive
from mycelium.tui.state.blocks.interactive import acted_on as with_acts
from mycelium.tui.state.blocks.model import FENCE, Block, BlockRef, source_key

#: Every fence drawn as a block.
BLOCK_FENCES = frozenset({FENCE, *FENCES.values()})

#: How many lines a code block shows before it folds, unless the message is open.
CODE_FOLD = 6

_BULLETS = ("• ", "◦ ", "▪ ")
_TASK_BOX = re.compile(r"^\[([ xX])\]\s+")
_PARSER = MarkdownIt("commonmark", {"breaks": True, "html": True}).enable(
    ["table", "strikethrough"]
)


@dataclass(frozen=True)
class Context:
    """What drawing a message needs beyond its text."""

    palette: Palette
    #: A thread's short id to its episode and title, so a short id in prose
    #: says which of the room's threads it names.
    threads: Mapping[str, tuple[str, str | None]] = field(default_factory=dict)
    #: Whether the message is open, so its code blocks don't fold.
    open: bool = False
    #: Words to light where the message draws them: what's chosen in its menu.
    lit: str | None = None
    #: A memory's frozen blocks, by their fence's text (:func:`source_key`).
    blocks: Mapping[str, Block] = field(default_factory=dict)
    #: What readers did with its checks and follow-ups, by the fence's text.
    acted: Mapping[BlockRef, Acted] = field(default_factory=dict)
    #: The blocks the reader unfolded, by the fence's text.
    unfolded: frozenset[str] = frozenset()
    #: When it's drawn, so a block's byline says how long ago it ran.
    now: datetime | None = None

    def style(self, color: str, *, bold: bool = False, italic: bool = False) -> Style:
        return Style(color=color, bold=bold or None, italic=italic or None)


def render(text: str, ctx: Context) -> RenderableType:
    """``text`` as markdown, drawn for the terminal."""
    tree = SyntaxTreeNode(_PARSER.parse(text))
    return Group(*_spaced(list(_blocks(tree.children, ctx))))


def parts(text: str, ctx: Context) -> list[tuple[RenderableType, BlockRef | None]]:
    """``text`` drawn in pieces, so a reader can stop on each block: the
    markdown between blocks as one piece, and each block's fence as its own,
    with which block it is."""
    out: list[tuple[RenderableType, BlockRef | None]] = []
    run: list[RenderableType] = []
    for node in SyntaxTreeNode(_PARSER.parse(text)).children:
        fence = node.info.strip() if node.type == "fence" else ""
        if fence in BLOCK_FENCES:
            if run:
                out.append((Group(*_spaced(run)), None))
                run = []
            ref = BlockRef(fence, source_key(node.content))
            out.append((_frozen(fence, node.content, ctx), ref))
        elif (drawn := _block(node, ctx)) is not None:
            run.append(drawn)
    if run:
        out.append((Group(*_spaced(run)), None))
    return out


def first_line(text: str) -> str:
    """The plain words of ``text``'s first block, on one line, as the app's
    ``askLine`` reads an ask for a row: no marks, a list item or heading as
    its words."""
    for token in _PARSER.parse(text):
        if token.type == "inline" and token.children is not None:
            said = "".join(
                " " if child.type in ("softbreak", "hardbreak") else child.content
                for child in token.children
                if child.type in ("text", "code_inline", "softbreak", "hardbreak")
            )
            return " ".join(said.split())
    return ""


def _spaced(blocks: list[RenderableType]) -> Iterable[RenderableType]:
    """Blocks with one empty line between them, as paragraphs are set apart."""
    for i, block in enumerate(blocks):
        if i:
            yield Text()
        yield block


def _blocks(nodes: Iterable[SyntaxTreeNode], ctx: Context) -> Iterable[RenderableType]:
    for node in nodes:
        drawn = _block(node, ctx)
        if drawn is not None:
            yield drawn


def _block(node: SyntaxTreeNode, ctx: Context) -> RenderableType | None:  # noqa: PLR0911
    p = ctx.palette
    match node.type:
        case "paragraph":
            return _inline_of(node, ctx)
        case "heading":
            return _heading(node, ctx)
        case "bullet_list" | "ordered_list":
            return _list(node, ctx, depth=0)
        case "blockquote":
            inner = Group(*_spaced(list(_blocks(node.children, ctx))))
            return Prefixed(inner, Text("│ ", ctx.style(p.accent2)))
        case "fence" if node.info.strip() in BLOCK_FENCES:
            return _frozen(node.info.strip(), node.content, ctx)
        case "fence":
            return _code(node.content, node.info.strip(), ctx)
        case "code_block":
            return _code(node.content, "", ctx)
        case "hr":
            return Rule(ctx.style(p.border))
        case "table":
            return _table(node, ctx)
        case "html_block":
            return Text(node.content.rstrip("\n"), ctx.style(p.code_fg))
    return None


def _heading(node: SyntaxTreeNode, ctx: Context) -> RenderableType:
    p = ctx.palette
    text = _inline_of(node, ctx)
    match node.tag:
        case "h1":
            text.stylize(ctx.style(p.accent, bold=True))
            return Group(text, Text("━" * text.cell_len, ctx.style(p.accent)))
        case "h2":
            text.stylize(Style(bold=True))
        case "h3":
            text.stylize(ctx.style(p.dim, bold=True))
        case _:
            text.stylize(ctx.style(p.dim, bold=True, italic=True))
    return text


def _list(node: SyntaxTreeNode, ctx: Context, depth: int) -> RenderableType:
    p = ctx.palette
    ordered = node.type == "ordered_list"
    start = int(str(node.attrs.get("start", 1))) if ordered else 1
    items = [c for c in node.children if c.type == "list_item"]
    width = len(f"{start + len(items) - 1}.") if ordered else 0
    drawn: list[RenderableType] = []
    for i, item in enumerate(items):
        parts: list[RenderableType] = []
        checked: bool | None = None
        for child in item.children:
            if child.type in ("bullet_list", "ordered_list"):
                parts.append(_list(child, ctx, depth + 1))
            elif child.type == "paragraph" and not parts:
                text = _inline_of(child, ctx)
                found = _TASK_BOX.match(text.plain)
                if found and not ordered:
                    checked = found.group(1) != " "
                    text = text[found.end() :]
                    if checked:
                        text.stylize(Style(color=p.dim, strike=True))
                parts.append(text)
            elif (block := _block(child, ctx)) is not None:
                parts.append(block)
        if ordered:
            marker = Text(f"{start + i}.".rjust(width) + " ", ctx.style(p.dim))
        elif checked is not None:
            marker = Text("☑ " if checked else "☐ ", ctx.style(p.green if checked else p.dim))
        else:
            marker = Text(_BULLETS[depth % len(_BULLETS)], ctx.style(p.dim))
        drawn.append(Prefixed(Group(*parts), marker, Text(" " * marker.cell_len)))
    return Group(*drawn)


def _code(source: str, lang: str, ctx: Context) -> RenderableType:
    p = ctx.palette
    lines = source.rstrip("\n").split("\n")
    folded = not ctx.open and len(lines) > CODE_FOLD
    shown = "\n".join(lines[: CODE_FOLD - 1] if folded else lines)
    body: list[RenderableType] = [
        Syntax(
            shown,
            lang or "text",
            theme=p.syntax,
            background_color=p.code,
            word_wrap=True,
            padding=(0, 1),
        )
    ]
    if folded:
        more = Text(" ")
        more.append("⋯ ", ctx.style(p.accent))
        more.append(f"{len(lines) - CODE_FOLD + 1} more lines", ctx.style(p.dim))
        body.append(Filled(more, p.code))
    if lang:
        body.insert(0, Filled(Text(lang, ctx.style(p.faint), justify="right"), p.code))
    return Group(*body)


def _frozen(fence: str, source: str, ctx: Context) -> RenderableType:
    """A block's fence: a ``mycelium-render`` fence's frozen block, the check
    or follow-up a fence of theirs writes, else its source and a note that
    it hasn't run yet. Nothing here runs it."""
    key = source_key(source)
    block = ctx.blocks.get(key) if fence == FENCE else None
    if block is not None:
        fold = None if ctx.open else CODE_FOLD
        return frozen.draw(block, ctx.palette, fold=fold, now=ctx.now, unfolded=key in ctx.unfolded)
    if (written := interactive(fence, key)) is not None:
        return acted_on.draw(
            with_acts(written, ctx.acted.get(BlockRef(fence, key))), ctx.palette, ctx.now
        )
    return Group(_code(source, fence, ctx), frame.not_rendered(ctx.palette))


def _table(node: SyntaxTreeNode, ctx: Context) -> RenderableType:
    table = Table(
        box=box.SQUARE,
        border_style=ctx.style(ctx.palette.border),
        header_style=Style(bold=True),
        expand=False,
    )
    for section in node.children:
        for tr in section.children:
            if section.type == "thead":
                for cell in tr.children:
                    table.add_column(_inline_of(cell, ctx), justify=_align(cell.attrs.get("style")))
            else:
                table.add_row(*(_inline_of(cell, ctx) for cell in tr.children))
    return table


def _align(style: object) -> JustifyMethod:
    value = str(style or "")
    if "center" in value:
        return "center"
    if "right" in value:
        return "right"
    return "left"


# ── Inline ──────────────────────────────────────────────────────────────────


def _inline_of(node: SyntaxTreeNode, ctx: Context) -> Text:
    out = Text(style=ctx.style(ctx.palette.fg))
    for child in node.children:
        _inline(child.children if child.type == "inline" else [child], ctx, out, Style())
    if ctx.lit:
        out.highlight_words([ctx.lit], Style(reverse=True))
    return out


def _inline(nodes: Iterable[SyntaxTreeNode], ctx: Context, out: Text, style: Style) -> None:
    p = ctx.palette
    for node in nodes:
        match node.type:
            case "text":
                _text(node.content, ctx, out, style)
            case "softbreak" | "hardbreak":
                out.append("\n")
            case "strong":
                _inline(node.children, ctx, out, style + Style(bold=True))
            case "em":
                _inline(node.children, ctx, out, style + Style(italic=True))
            case "s":
                _inline(node.children, ctx, out, style + Style(strike=True, color=p.dim))
            case "code_inline" | "html_inline":
                out.append(node.content, style + ctx.style(p.code_fg))
            case "link":
                href = str(node.attrs.get("href", "")) or None
                _inline(
                    node.children,
                    ctx,
                    out,
                    style + Style(color=p.accent, underline=True, link=href),
                )
            case "image":
                src = str(node.attrs.get("src") or "")
                name = str(node.attrs.get("alt") or "") or src.rsplit("/", 1)[-1]
                _chip(out, f"▣ {name}", ctx, link=src or None)
            case _:
                _inline(node.children, ctx, out, style)


def _text(text: str, ctx: Context, out: Text, style: Style) -> None:
    p = ctx.palette
    for span in tokens.spans(text, ctx.threads):
        match span.kind:
            case tokens.Kind.LINK:
                _chip(out, span.label or span.target or span.text, ctx)
            case tokens.Kind.EMBED:
                _chip(out, f"↳ {span.label or span.target}", ctx)
            case tokens.Kind.SKILL:
                _chip(out, span.text, ctx)
            case tokens.Kind.MENTION:
                out.append(span.text, style + _mention(span.label, ctx))
            case tokens.Kind.THREAD:
                out.append(span.text, style)
                if span.target is not None:
                    out.append(f" ↗ {span.label or 'thread'}", ctx.style(p.faint))
            case _:
                out.append(span.text, style)


def _chip(out: Text, label: str, ctx: Context, *, link: str | None = None) -> None:
    p = ctx.palette
    out.append(f" {label} ", Style(color=p.accent, bgcolor=p.sel, link=link))


def _mention(mode: str | None, ctx: Context) -> Style:
    return mention_style(mode, ctx.palette)


def mention_style(mode: str | None, p: Palette) -> Style:
    """How a mention is drawn in its form, in the chat and in the draft."""
    if mode == "silent":
        return Style(color=p.dim, italic=True)
    if mode == "urgent":
        return Style(color=p.red, bold=True)
    return Style(color=p.accent, bold=True)
