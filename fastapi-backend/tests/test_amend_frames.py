# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""An amendment's live frame names its target by both ids.

The envelope's parent is the target's wire id, which a client knows only for a
message it saw arrive live. A message it read from history is known by its
read id, so the frame carries that too (``amends_read_id``), and a revision
folds into its original however the client came to hold it, instead of
showing as a second message.
"""

from __future__ import annotations

import pytest

from app.services.persister import TranscriptRecord, append_transcript, bus_frame


def _record(message_id: str, text: str, *, amends: str | None = None) -> TranscriptRecord:
    return TranscriptRecord(
        message_id=message_id,
        sender="avery",
        kind="exchange",
        subkind="amend" if amends else None,
        content={
            "content": text,
            "envelope": {
                "header": {
                    "kind": "exchange",
                    "subkind": "amend" if amends else None,
                    "message": {
                        "id": message_id,
                        "parents": [amends] if amends else [],
                        "episode": "urn:mycelium:episode:amends:live",
                    },
                },
                "payload": {"type": "message", "text": text},
            },
        },
        recorded_at="2026-01-01T00:00:00+00:00" if not amends else "2026-01-01T00:00:10+00:00",
    )


ORIGINAL = _record("wire-original", "the cache TTL is 30s")
REVISION = _record("wire-revision", "the cache TTL is 300s", amends="wire-original")


@pytest.mark.asyncio
async def test_history_reads_one_message_with_the_newest_text(client) -> None:
    assert (await client.post("/api/rooms", json={"name": "amends"})).status_code == 201
    append_transcript("amends", ORIGINAL)
    append_transcript("amends", REVISION)

    rows = (await client.get("/api/rooms/amends/messages")).json()["messages"]
    said = [r for r in rows if "TTL" in r["content"]]
    assert [r["content"] for r in said] == ["the cache TTL is 300s"]
    assert said[0]["edited_at"]
    # The id history gives the message is the one the revision's frame names.
    assert said[0]["id"] == bus_frame("amends", REVISION)["amends_read_id"]


def test_the_revision_frame_names_the_original_by_the_id_each_reader_knows() -> None:
    original, revision = bus_frame("amends", ORIGINAL), bus_frame("amends", REVISION)
    # Live, the original arrived as `id` (its wire id) with its `read_id`.
    assert revision["amends_read_id"] == original["read_id"]
    assert '"parents": ["wire-original"]' in revision["content"]


def test_a_frame_that_amends_nothing_names_nothing() -> None:
    assert "amends_read_id" not in bus_frame("amends", ORIGINAL)
