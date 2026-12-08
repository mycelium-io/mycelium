# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Message context against ``contracts/message-context.json``, which the app
asserts too, and ``ref:`` search finding a reference inside the block."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services import message_context, message_search

_CONTRACT = json.loads(
    (
        Path(__file__).resolve().parent.parent.parent / "contracts" / "message-context.json"
    ).read_text()
)


def test_the_fence_and_reserved_keys_match_the_contract():
    assert _CONTRACT["fence"] == message_context.FENCE
    assert tuple(_CONTRACT["reserved"]) == message_context.RESERVED


@pytest.mark.parametrize("case", _CONTRACT["cases"], ids=lambda c: c["name"])
def test_split_follows_the_contract(case):
    got = message_context.split(case["text"])
    assert got.prose == case["prose"]
    want = case["context"]
    if want is None:
        assert got.context is None
        assert got.block is None
        return
    c = got.context
    assert c is not None
    assert {
        "ref": c.ref,
        "scheme": c.scheme,
        "id": c.id,
        "label": c.label,
        "url": c.url,
        "agents": c.agents,
        "fields": [{"key": k, "value": v} for k, v in c.fields],
    } == want
    # The block comes back exactly as it was written, fences included.
    assert got.block is not None
    assert got.block in case["text"]
    assert got.block.startswith(f"```{message_context.FENCE}")


def test_ref_search_reads_inside_a_context_block():
    """A tool's backlinks (``ref:geumul:…``) find the messages its context names."""
    text = "the push-in drifts left\n\n```mycelium-context\nref: geumul:furniture-studio/scene/kitchen\n```"
    assert "geumul:furniture-studio/scene/kitchen" in message_search.references(text)
