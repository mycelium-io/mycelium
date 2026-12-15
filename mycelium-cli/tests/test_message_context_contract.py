# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The CLI's message-context reader against ``contracts/message-context.json``:
it splits every case the way the hub and the app do."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from mycelium import message_context

CONTRACT = json.loads(
    (
        Path(__file__).resolve().parent.parent.parent / "contracts" / "message-context.json"
    ).read_text()
)


def test_fence_and_reserved_keys_match() -> None:
    assert CONTRACT["fence"] == message_context.FENCE
    assert set(message_context.RESERVED) == set(CONTRACT["reserved"])


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["name"])
def test_case_splits_as_the_contract_says(case: dict) -> None:
    split = message_context.split(case["text"])
    assert split.prose == case["prose"]
    if case["context"] is None:
        assert split.context is None
        return
    assert split.context is not None
    got = asdict(split.context)
    got["fields"] = [{"key": k, "value": v} for k, v in got["fields"]]
    assert got == case["context"]
