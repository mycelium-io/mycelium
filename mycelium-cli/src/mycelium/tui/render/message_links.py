# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A message's links, drawn where its prose names them.

The spans are :mod:`..state.message_links`'s, the one recognizer the chat and
a message's Enter menu share. A memory (``[[key]]``, ``myc://``, a key the
room has) and a ``/skill`` are chips. A mention is drawn in its form, and a
thread id says which thread. A web address, or a ``scheme:id`` the person's
``[links]`` opens, is a link the terminal can follow. An email address and a
path stay text: nothing on this computer can be sure to open them, so the
Enter menu copies them instead.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from rich.style import Style

from mycelium import mentions
from mycelium.tui.state.links import href, is_web
from mycelium.tui.state.message_links.find import (
    code_span_link,
    is_directive,
    links,
    memory_link,
)
from mycelium.tui.state.message_links.shapes import Kind, web_address

if TYPE_CHECKING:
    from rich.text import Text

    from mycelium.tui.render.markdown import Context
    from mycelium.tui.render.palette import Palette
    from mycelium.tui.state.message_links.find import Span


def prose(text: str, ctx: Context, out: Text, style: Style, *, linked: bool = False) -> None:
    """``text`` onto ``out``, each link drawn as its kind. Inside a markdown
    link's own words (``linked``), only a mention keeps its look, as in the app."""
    at = 0
    for span in links(text, ctx.known):
        out.append(text[at : span.start], style)
        if linked and span.kind is not Kind.MENTION:
            out.append(span.text, style)
        else:
            _span(span, ctx, out, style)
        at = span.end
    out.append(text[at:], style)


def code(text: str, ctx: Context, out: Text, style: Style) -> None:
    """A code span: as written, unless the whole of it is one memory key or
    thread id, the way agents quote one, which links like the bare one."""
    span = code_span_link(text, ctx.known)
    if span is not None and span.kind is Kind.MEMORY_KEY:
        chip(out, span.text, ctx.palette)
        return
    out.append(text, style)
    if span is not None and span.kind is Kind.THREAD:
        _thread_title(span.text, ctx, out)


def chip(out: Text, label: str, p: Palette, *, link: str | None = None) -> None:
    out.append(f" {label} ", Style(color=p.accent, bgcolor=p.sel, link=link))


def mention_style(mode: str | None, p: Palette) -> Style:
    """How a mention is drawn in its form, in the chat and in the draft."""
    if mode == "silent":
        return Style(color=p.dim, italic=True)
    if mode == "urgent":
        return Style(color=p.red, bold=True)
    return Style(color=p.accent, bold=True)


def _span(span: Span, ctx: Context, out: Text, style: Style) -> None:
    p = ctx.palette
    match span.kind:
        case Kind.WIKILINK | Kind.MYC:
            _memory(span, ctx, out, style)
        case Kind.MEMORY_KEY | Kind.SKILL:
            chip(out, span.text, p)
        case Kind.MENTION:
            sigil = span.text[1:2] if span.text[1:2] in mentions.MODES else ""
            out.append(span.text, style + mention_style(mentions.MODES[sigil], p))
        case Kind.THREAD:
            out.append(span.text, style)
            _thread_title(span.text, ctx, out)
        case Kind.URL:
            _link(span.text, web_address(span.text), p, out, style)
        case Kind.REF:
            _link(span.text, href(ctx.addresses, span.text), p, out, style)
        case _:
            out.append(span.text, style)


def _memory(span: Span, ctx: Context, out: Text, style: Style) -> None:
    link = memory_link(span)
    if link is None:
        if not is_directive(span):
            out.append(span.text, style)
        return
    shown = link.label or link.key
    chip(out, f"↳ {shown}" if link.embed else shown, ctx.palette)


def _link(text: str, url: str | None, p: Palette, out: Text, style: Style) -> None:
    if url is None or not is_web(url):
        out.append(text, style)
        return
    out.append(text, style + Style(color=p.accent, underline=True, link=url))


def _thread_title(short: str, ctx: Context, out: Text) -> None:
    _, title = ctx.threads[short]
    out.append(f" ↗ {title or 'thread'}", ctx.style(ctx.palette.faint))
