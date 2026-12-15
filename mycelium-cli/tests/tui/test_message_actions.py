# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Contract drift guard for what acting on a message writes (TUI side). The
app writes the same from its own copy (``lib/message-actions.ts``), and both
assert ``contracts/message-actions.json``."""

from __future__ import annotations

import json
from pathlib import Path

from mycelium.tui.state.message_actions import (
    append_to_draft,
    quote_text,
    reply_text,
    silence_mentions,
    task_body,
    task_title,
)

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "message-actions.json").read_text("utf-8")
)


def test_replies_and_quotes_as_frozen() -> None:
    for c in CONTRACT["reply"]:
        assert reply_text(c["sender"]) == c["text"]
    for c in CONTRACT["silence"]:
        assert silence_mentions(c["text"]) == c["silent"]
    for c in CONTRACT["quote"]:
        assert quote_text(c["content"], c["sender"]) == c["text"]
    for c in CONTRACT["append"]:
        assert append_to_draft(c["draft"], c["text"]) == c["draft_after"], c


def test_makes_a_task_from_a_message_as_frozen() -> None:
    for c in CONTRACT["task_title"]:
        assert task_title(c["content"]) == c["title"], c
    for c in CONTRACT["task_body"]:
        assert task_body(c["content"], c["sender"], c["link"]) == c["body"]
