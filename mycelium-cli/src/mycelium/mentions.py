# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Mentions in message text, as ``contracts/mentions.json`` freezes them.

Three forms: ``@handle`` asks, ``@~handle`` names without waking and ``@!handle``
interrupts. A token counts only at the start of the text or after whitespace,
``(`` or ``<``, and never inside code. The hub's own copy is
``persister.blank_code`` and its mention reader; this is the CLI's, read by
``room export`` and by the TUI, and asserted in
``tests/test_mentions_contract.py``.
"""

from __future__ import annotations

import re

#: One part of a handle: dots inside, never at its end.
_PART = r"[A-Za-z0-9](?:[\w.-]*[\w-])?"
#: A handle: a part, and a subagent's ``:name`` after it.
HANDLE = rf"{_PART}(?::{_PART})?"
#: A mention: its sigil (``""``, ``"!"`` or ``"~"``) and its handle, at the start of
#: the text or after whitespace, ``(`` or ``<``. Match it on :func:`blank_code`'s
#: output, so nothing inside code counts.
MENTION = re.compile(rf"(?:^|(?<=[\s(<]))@([!~]?)({HANDLE})")
#: How each sigil says it.
MODES = {"": "plain", "!": "urgent", "~": "silent"}
#: ``@here`` and ``@all`` mention a group, never a member called that.
GROUPS = frozenset({"here", "all"})
_FENCE_OPEN = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")
_BLANK_LINE = re.compile(r"\n[ \t]*\n")
#: What code is replaced with before matching: no word character, no
#: whitespace, so it neither extends a handle nor starts one.
_CODE_MASK = "\x00"


def _mask(text: str) -> str:
    return "".join("\n" if c == "\n" else _CODE_MASK for c in text)


def _blank_fences(text: str) -> str:
    out: list[str] = []
    fence: str | None = None
    for line in text.split("\n"):
        if fence is not None:
            if re.fullmatch(rf"[ \t]*{re.escape(fence[0])}{{{len(fence)},}}[ \t]*", line):
                fence = None
            out.append(_mask(line))
            continue
        opened = _FENCE_OPEN.match(line)
        if opened and not (opened.group(1)[0] == "`" and "`" in opened.group(2)):
            fence = opened.group(1)
            out.append(_mask(line))
            continue
        out.append(line)
    return "\n".join(out)


def _backtick_run(text: str, start: int) -> int:
    end = start
    while end < len(text) and text[end] == "`":
        end += 1
    return end


def blank_code(text: str) -> str:
    """``text`` with its fenced blocks and code spans masked, same length.

    The CLI's copy of the hub's ``persister.blank_code``: a code span closes on
    the next backtick run of its own length within its paragraph, a run with no
    such close is literal backticks, and a fence runs to its close or the end.
    """
    text = _blank_fences(text)
    out: list[str] = []
    i = 0
    while i < len(text):
        if text[i] != "`":
            out.append(text[i])
            i += 1
            continue
        run_end = _backtick_run(text, i)
        run = run_end - i
        close = -1
        k = run_end
        while k < len(text):
            if text[k] != "`":
                k += 1
                continue
            k_end = _backtick_run(text, k)
            if k_end - k == run:
                close = k
                break
            k = k_end
        if close == -1 or _BLANK_LINE.search(text, run_end, close):
            out.append(text[i:run_end])
            i = run_end
            continue
        out.append(_mask(text[i : close + run]))
        i = close + run
    return "".join(out)


def mentions(text: str) -> list[dict[str, str]]:
    """Every ``@handle`` in prose, with how it was said: plain, silent ``@~`` or urgent ``@!``.

    A handle inside code is quoted, not mentioned, so it isn't listed. Nor is
    ``@here`` or ``@all``: those name a group, never a member called that.
    """
    return [
        {"handle": handle, "mode": MODES[mode]}
        for mode, handle in MENTION.findall(blank_code(text))
        if handle.lower() not in GROUPS
    ]
