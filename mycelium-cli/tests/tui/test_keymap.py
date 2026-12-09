# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Every key in the table does something where it's bound."""

from __future__ import annotations

import pytest

from mycelium.tui import keymap
from mycelium.tui.app import MyceliumApp
from mycelium.tui.ui.widgets.composer import Draft
from mycelium.tui.ui.widgets.timeline import Timeline

OWNERS = {keymap.Where.APP: MyceliumApp, keymap.Where.DRAFT: Draft, keymap.Where.TIMELINE: Timeline}


@pytest.mark.parametrize("key", keymap.KEYS, ids=lambda k: f"{k.where}:{k.keys}")
def test_each_keys_action_exists(key: keymap.Key) -> None:
    name = key.action.split("(")[0]
    assert hasattr(OWNERS[key.where], f"action_{name}"), name


def test_the_keys_screen_lists_each_key_once() -> None:
    shown = [keys for keys, _ in keymap.listed()]
    assert len(shown) == len(set(zip(shown, [s for _, s in keymap.listed()], strict=True)))
