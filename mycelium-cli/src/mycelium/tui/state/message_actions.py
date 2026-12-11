# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What acting on a message writes, as the app's message bar writes it
(``lib/message-actions.ts``): a reply or a quote added to the draft, and the
title and body of a task made from the message. The cases both copies answer
alike are frozen in ``contracts/message-actions.json``. Its patterns read
``\\w`` as ASCII, as JavaScript does."""

from __future__ import annotations

import re

#: Where a mention can start, so an address in ``a@b.com`` isn't one.
_MENTION_START = re.compile(r"(^|[\s(<])@!?(?=[A-Za-z0-9])")
#: How long a task's title runs before it's cut at a word.
TITLE_MAX = 80


def reply_text(sender: str) -> str:
    """A reply names the sender, which notifies them."""
    return f"@{sender} "


def silence_mentions(text: str) -> str:
    """Every mention in ``text`` made silent: ``@name`` and ``@!name`` become
    ``@~name``."""
    return _MENTION_START.sub(r"\1@~", text)


def quote_text(content: str, sender: str) -> str:
    """A quote notifies nobody: the sender named silently, and every mention
    in the quoted text made silent too. Blank lines stay inside the quote."""
    lines = silence_mentions(content.strip()).split("\n")
    quoted = []
    for i, line in enumerate(lines):
        text = f"@~{sender}: {line}" if i == 0 else line
        quoted.append(f"> {text}" if text.strip() else ">")
    return "\n".join(quoted) + "\n\n"


def append_to_draft(draft: str, text: str) -> str:
    """The draft with ``text`` added after what's already typed. A reply to
    someone the draft already mentions adds nothing."""
    mention = re.fullmatch(r"@([\w.-]+) ", text, re.ASCII)
    if mention and re.search(rf"(^|\s)@{re.escape(mention.group(1))}(?![\w.-])", draft, re.ASCII):
        return draft
    if not draft.strip():
        return text
    if draft.endswith("\n\n"):
        return draft + text
    # A quote is a block of its own; a mention carries on the line.
    if text.startswith(">"):
        return f"{draft.rstrip(chr(10))}\n\n{text}"
    return draft + text if draft[-1:].isspace() else f"{draft} {text}"


def task_title(content: str) -> str:
    """A task's title from a message: its first line of words, without
    markdown or mention sigils, cut at a word near :data:`TITLE_MAX`."""
    line = next((t for t in (_plain(raw) for raw in content.split("\n")) if t), "")
    if not line:
        return "Follow up on a message"
    if len(line) <= TITLE_MAX:
        return line
    cut = line[:TITLE_MAX]
    space = cut.rfind(" ")
    return re.sub(r"[\s,.;:]+$", "", cut[:space] if space > TITLE_MAX / 2 else cut) + "…"


def task_body(content: str, sender: str, link: str | None = None) -> str:
    """A task's body from a message: the message quoted, its mentions silent
    as in :func:`quote_text`, and where it was said."""
    quoted = "\n".join(
        f"> {line}" if line.strip() else ">"
        for line in silence_mentions(content.strip()).split("\n")
    )
    said = f"[a message]({link})" if link else "a message"
    return f"{quoted}\n\nFrom {said} by @~{sender} in the channel.\n"


def _plain(line: str) -> str:
    line = re.sub(r"^\s*(?:>\s*)+", "", line)
    line = re.sub(r"^\s*(?:#{1,6}\s+|[-*+]\s+|\d+\.\s+)", "", line)
    line = re.sub(r"!?\[\[([^\]\n]+)\]\]", r"\1", line)
    line = re.sub(r"\[([^\]\n]+)\]\([^)\s]+\)", r"\1", line)
    line = re.sub(r"[*_`~]+", "", line)
    line = re.sub(r"(^|\s)@[~!]?(?=\w)", r"\1", line, flags=re.ASCII)
    return re.sub(r"\s+", " ", line).strip()
