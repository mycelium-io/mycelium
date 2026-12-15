# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The docs on message context against ``contracts/message-context.json``: the
guide's example is a block the app and the hub read as context, and the key
tables in the guide and the Messages reference name exactly the reserved keys."""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DOCS = ROOT / "mycelium-cli" / "src" / "mycelium" / "docs"
CONTRACT = json.loads((ROOT / "contracts" / "message-context.json").read_text())


def _blocks(text: str) -> list[str]:
    fence = re.escape(CONTRACT["fence"])
    return re.findall(rf"^```{fence}\n(.*?)\n```$", text, re.M | re.S)


def _table_keys(text: str) -> list[str]:
    """The keys in the first table whose header is ``| Key | ...``."""
    lines = text.splitlines()
    start = next(i for i, ln in enumerate(lines) if ln.startswith("| Key |"))
    keys = []
    for ln in lines[start + 2 :]:
        if not ln.startswith("|"):
            break
        keys.append(ln.split("|")[1].strip().strip("`"))
    return keys


def test_the_guides_example_is_context():
    blocks = _blocks((DOCS / "guides" / "message-context.md").read_text())
    assert blocks, "the guide shows a context block"
    for block in blocks:
        values = dict(
            ln.split(":", 1) for ln in block.splitlines() if re.match(r"^[A-Za-z][\w-]*\s*:", ln)
        )
        assert re.fullmatch(r"[A-Za-z][\w-]*:\S+", values["ref"].strip()), block
        if "url" in values:
            assert re.match(r"https?://", values["url"].strip())


def test_the_key_tables_name_exactly_the_reserved_keys():
    reserved = list(CONTRACT["reserved"])
    for page in (DOCS / "guides" / "message-context.md", DOCS / "reference" / "messages.md"):
        assert _table_keys(page.read_text()) == reserved, page.name
