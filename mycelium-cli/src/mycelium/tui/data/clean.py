# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Control characters out of everything the hub sends, before it's drawn.

Any agent or tool in a room can write the messages and memories the TUI
draws, and neither Rich nor Textual takes an escape sequence out of text: an
OSC 52 in a message would write the person's clipboard, an OSC 8 draw a link
whose address isn't its text, and the rest do whatever that terminal acts on.

So the data layer's two ways out, :class:`~.session.Session`'s calls
(:func:`scrubbed_calls`) and the live feed (:func:`~.feed.follow`), hand back
values with no control character but newline and tab in any string. The values
are what come out after the JSON is parsed, since inside a frame's JSON an
escape is still written ``\\u001b``.
"""

from __future__ import annotations

import dataclasses
import functools
import re
from collections.abc import Callable, Mapping
from enum import Enum
from types import MappingProxyType
from typing import Any

#: C0 but newline and tab, DEL, and C1: everything a terminal may act on.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def text(said: str) -> str:
    return CONTROL.sub("", said)


def scrub[T](value: T) -> T:
    """``value`` with every string in it cleaned, through frozen dataclasses,
    tuples, lists and mappings; the same object when there was nothing to
    clean. An enum is the code's own word, never the hub's, and is kept."""
    return _scrub(value)


def _scrub(value: Any) -> Any:  # noqa: ANN401, PLR0911 - any value the data layer hands out
    if isinstance(value, Enum):
        return value
    if isinstance(value, str):
        cleaned = text(value)
        return value if cleaned == value else type(value)(cleaned)
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        changed = {
            f.name: new
            for f in dataclasses.fields(value)
            if f.init and (new := _scrub(old := getattr(value, f.name))) is not old
        }
        return dataclasses.replace(value, **changed) if changed else value
    if isinstance(value, tuple | list):
        items = [_scrub(v) for v in value]
        if all(a is b for a, b in zip(items, value, strict=True)):
            return value
        return type(value)(items)
    if isinstance(value, Mapping):
        pairs = {_scrub(k): _scrub(v) for k, v in value.items()}
        if all(k in value and value[k] is v for k, v in pairs.items()):
            return value
        return (
            MappingProxyType(pairs) if isinstance(value, MappingProxyType) else type(value)(pairs)
        )
    return value


def scrubbed_calls[C: type](cls: C) -> C:
    """Every public method of ``cls`` hands back its value scrubbed."""
    for name, method in list(vars(cls).items()):
        if not name.startswith("_") and callable(method):
            setattr(cls, name, _scrubbed(method))
    return cls


def _scrubbed[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(method)
    def call(*args: P.args, **kwargs: P.kwargs) -> R:
        return scrub(method(*args, **kwargs))

    call.scrubbed = True  # ty: ignore[unresolved-attribute]
    return call
