# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""
Deep message search: the faceted grammar, and ``GET /rooms/{room}/messages/search``
over a seeded transcript with a task thread in it.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.services import facet_query, message_format, message_search, persister, tasks
from app.services.filesystem import get_room_dir
from app.services.message_format import serialize_content
from app.services.message_models import Kind

NOW = datetime(2026, 9, 10, 12, 0, tzinfo=UTC)
ROOM = "dependencies"

# ── the grammar ───────────────────────────────────────────────────────────────


def test_fields_phrases_negation_and_shorthand_split_out_of_the_text():
    q = message_search.parse('@dan to:builder "npm ci" lockfile -cooldown -stance:reject')
    assert q.terms == ("lockfile",)
    assert q.phrases == ("npm ci",)
    assert q.excluded == ("cooldown",)
    assert [(c.field, c.value, c.negate) for c in q.clauses] == [
        ("from", "dan", False),
        ("to", "builder", False),
        ("stance", "reject", True),
    ]


def test_aliases_land_on_the_canonical_field():
    q = message_search.parse("sender:dan row:work/x episode:abc")
    assert [c.field for c in q.clauses] == ["from", "task", "thread"]


def test_time_bounds_read_ages_dates_and_days():
    q = message_search.parse("after:2h before:2026-09-10", now=NOW)
    assert q.after == NOW - timedelta(hours=2)
    assert q.before == datetime(2026, 9, 10, tzinfo=UTC)

    day = message_search.parse("on:2026-09-03", now=NOW)
    assert day.after == datetime(2026, 9, 3, tzinfo=UTC)
    assert day.before == datetime(2026, 9, 4, tzinfo=UTC)

    yesterday = message_search.parse("on:yesterday", now=NOW)
    assert yesterday.after == datetime(2026, 9, 9, tzinfo=UTC)


def test_unreadable_scope_is_reported_not_dropped():
    q = message_search.parse("after:someday sort:loudest hello", now=NOW)
    assert q.problems == ("after:someday", "sort:loudest")
    assert q.after is None
    assert q.sort == "newest"
    assert q.terms == ("hello",)


def test_a_value_outside_a_closed_field_is_a_problem():
    q = message_search.parse("has:linkz in:thread")
    assert q.problems == ("has:linkz",)


def test_a_field_with_no_value_yet_narrows_nothing():
    q = message_search.parse("lockfile from: task: -stance:")
    assert q.terms == ("lockfile",)
    assert q.clauses == ()
    assert q.excluded == ()


def test_an_undeclared_prefix_is_free_text():
    q = message_search.parse("https://example.test/a nope:value")
    assert q.clauses == ()
    assert q.terms == ("https://example.test/a", "nope:value")


def test_facet_counts_ignore_their_own_field():
    """After choosing one sender, the sender facet still lists the others."""
    docs = [("a", "x"), ("a", "y"), ("b", "x")]
    fields = [
        facet_query.Field("from", lambda d: [d[0]]),
        facet_query.Field("tag", lambda d: [d[1]]),
    ]
    out = facet_query.run(
        docs,
        facet_query.parse("from:a", ["from", "tag"]),
        fields,
        text=lambda _d: "",
        when=lambda _d: NOW,
    )
    assert len(out.hits) == 2
    assert {b.value: b.count for b in out.facets["from"]} == {"a": 2, "b": 1}
    assert {b.value: b.count for b in out.facets["tag"]} == {"x": 1, "y": 1}


@pytest.mark.parametrize(
    ("query", "found"),
    [
        # A word matches a whole word, whatever its case or the punctuation by it.
        ("ready", ["Ready.", "is it ready?", "ready to merge"]),
        # A phrase the same way: "ready to" is inside "already tomorrow" twice over.
        ('"ready to"', ["ready to merge"]),
        # And a word left out leaves out only that word, not one it is inside.
        ("-ready", ["already tomorrow", "unready", "fixes #1399.", "#13990"]),
        # Punctuation in the word itself still matches as typed.
        ("#1399", ["fixes #1399."]),
    ],
)
def test_free_text_matches_whole_words_never_part_of_one(query, found):
    """``ready`` is not in "already": the search ⌘F, ``room search`` and subscriptions share."""
    docs = [
        "Ready.",
        "is it ready?",
        "ready to merge",
        "already tomorrow",
        "unready",
        "fixes #1399.",
        "#13990",
    ]
    out = facet_query.run(
        docs,
        facet_query.parse(query, []),
        [],
        text=lambda d: d,
        when=lambda _d: NOW,
    )
    assert sorted(d for d, _ in out.hits) == sorted(found)


def test_a_snippet_centers_on_the_word_not_a_word_it_is_inside():
    text = "already " + "x " * 200 + "ready now"
    assert "ready now" in facet_query.snippet(text, ["ready"], width=60)


# ── the route ─────────────────────────────────────────────────────────────────


def _say(
    message_id: str,
    *,
    sender: str,
    text: str,
    at: datetime,
    episode: str | None = None,
    recipients: list[str] | None = None,
    stance: str | None = None,
) -> None:
    env = message_format.build_envelope(
        kind=Kind.exchange,
        episode=episode or message_format.live_episode_urn(ROOM),
        sender=sender,
        recipients=recipients or [message_format.SYSTEM_ACTOR_ID],
        topic=f"urn:mycelium:topic:{ROOM}",
        message_id=message_id,
        payload_type="reply",
        payload_data={"action": stance} if stance else None,
    )
    record = persister.record_from(
        env, serialize_content(env, extra={"content": text}), now=at.isoformat()
    )
    persister.append_transcript(ROOM, record)


@pytest.fixture
async def seeded(monkeypatch) -> str:
    monkeypatch.setattr("app.routes.memory.embed_text", lambda _text: [0.0])
    get_room_dir(ROOM)
    row = await tasks.create_task(ROOM, "Pin the lockfile", created_by="julia")
    thread = row.model_dump().get("episode") or tasks.episode_of(ROOM, row.key)
    assert thread
    old = datetime.now(UTC) - timedelta(days=3)
    recent = datetime.now(UTC) - timedelta(minutes=30)
    _say("m1", sender="julia", text="@builder can you pin the lockfile?", at=old)
    _say(
        "m2", sender="builder", text="On it, see https://registry.test", at=old + timedelta(hours=1)
    )
    _say(
        "m3",
        sender="builder",
        text="Pinned 4.1.2, ready for review @reviewer",
        at=recent,
        episode=thread,
        recipients=["reviewer"],
    )
    _say(
        "m4",
        sender="reviewer",
        text="Lockfile diff looks right, cc @~builder",
        at=recent + timedelta(minutes=5),
        episode=thread,
        stance="accept",
    )
    return thread


#: Each seeded message by the first word it says.
_BY_WORD = {"@builder": "m1", "On": "m2", "Pinned": "m3", "Lockfile": "m4"}


def _ids(body: dict) -> list[str]:
    return [_BY_WORD[h["message"]["content"].split()[0]] for h in body["hits"]]


async def _search(client: AsyncClient, q: str, **params) -> dict:
    resp = await client.get(f"/api/rooms/{ROOM}/messages/search", params={"q": q, **params})
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_empty_query_reads_the_whole_room_newest_first(client, seeded):
    body = await _search(client, "")
    assert body["total"] == 4
    assert [h["message"]["content"][:6] for h in body["hits"]] == [
        "Lockfi",
        "Pinned",
        "On it,",
        "@build",
    ]
    assert {b["value"] for b in body["facets"]["from"]} == {"julia", "builder", "reviewer"}
    assert "from" in body["fields"]


@pytest.mark.asyncio
async def test_words_and_sender_narrow_together(client, seeded):
    body = await _search(client, "lockfile from:reviewer")
    assert _ids(body) == ["m4"]
    # The sender facet still offers julia, whose message also says lockfile.
    assert {b["value"]: b["count"] for b in body["facets"]["from"]} == {"julia": 1, "reviewer": 1}


@pytest.mark.asyncio
async def test_task_field_finds_a_thread_by_its_title_and_names_it(client, seeded):
    body = await _search(client, "task:lockfile")
    assert set(_ids(body)) == {"m3", "m4"}
    hit = body["hits"][0]
    assert hit["task_title"] == "Pin the lockfile"
    assert hit["thread"] == seeded
    assert body["facets"]["task"][0]["label"] == "Pin the lockfile"


@pytest.mark.asyncio
async def test_in_stance_to_mentions_and_has(client, seeded):
    assert _ids(await _search(client, "in:channel")) == [
        "m2",
        "m1",
    ]
    assert _ids(await _search(client, "stance:accept")) == ["m4"]
    assert _ids(await _search(client, "to:reviewer")) == ["m3"]
    assert _ids(await _search(client, "@builder -in:thread")) == ["m2"]
    # A silent `@~builder` names builder too: it is found, though it woke nobody.
    assert _ids(await _search(client, "mentions:builder")) == ["m4", "m1"]
    assert _ids(await _search(client, "has:link")) == ["m2"]


@pytest.mark.asyncio
async def test_time_bounds_and_sort(client, seeded):
    recent = await _search(client, "after:1h sort:oldest")
    assert _ids(recent) == ["m3", "m4"]
    older = await _search(client, "before:1d")
    assert _ids(older) == ["m2", "m1"]


@pytest.mark.asyncio
async def test_cursor_pages_without_repeating(client, seeded):
    first = await _search(client, "", limit=3)
    assert first["next_cursor"]
    second = await _search(client, "", limit=3, cursor=first["next_cursor"])
    ids = [h["message"]["id"] for h in first["hits"] + second["hits"]]
    assert len(ids) == 4
    assert len(set(ids)) == 4
    assert second["next_cursor"] is None


@pytest.mark.asyncio
async def test_context_brings_the_neighbors_from_the_same_thread(client, seeded):
    body = await _search(client, "diff looks", context=2)
    hit = body["hits"][0]
    assert [m["content"][:6] for m in hit["context_before"]] == ["Pinned"]
    assert hit["context_after"] == []


@pytest.mark.parametrize(
    ("text", "refs"),
    [
        (
            "New take: `geumul:chair@v3`, and shotkit:take-12.",
            ("geumul:chair@v3", "shotkit:take-12"),
        ),
        ("Compare geumul:chair@v2 with geumul:chair@v3", ("geumul:chair@v2", "geumul:chair@v3")),
        ("(see geumul:lamp/base)", ("geumul:lamp/base",)),
        ("meet at 10:30 or 9:15", ()),
        ("read https://example.com/a:b and myc://context/stack", ()),
        ("the thread is urn:ioc:episode:1234", ()),
        ("great work :tada: everyone", ()),
        ("Note: nothing here", ()),
    ],
)
def test_references_are_scheme_id_words_and_nothing_else_with_a_colon(text, refs):
    assert message_search.references(text) == refs


@pytest.mark.asyncio
async def test_ref_finds_a_reference_any_version_or_any_of_its_scheme(client, seeded):
    later = datetime.now(UTC) - timedelta(minutes=10)
    _say("r1", sender="builder", text="Chair v2 is up: geumul:chair@v2", at=later)
    _say("r2", sender="builder", text="Chair v3: geumul:chair@v3", at=later, episode=seeded)
    _say("r3", sender="julia", text="And the lamp, geumul:lamp", at=later)
    _say("r4", sender="julia", text="Take shotkit:take-12 at 10:30", at=later)

    def said(body: dict) -> set[str]:
        return {h["message"]["content"].split(":")[0] for h in body["hits"]}

    every_chair = await _search(client, "ref:geumul:chair")
    assert said(every_chair) == {"Chair v2 is up", "Chair v3"}
    assert said(await _search(client, "ref:geumul:chair@v3")) == {"Chair v3"}
    assert said(await _search(client, "ref:GEUMUL:")) == {
        "Chair v2 is up",
        "Chair v3",
        "And the lamp, geumul",
    }
    assert said(await _search(client, "-ref:geumul: ref:shotkit:")) == {"Take shotkit"}
    # `has:ref` is every message that names one, for the app's Links view.
    assert said(await _search(client, "has:ref")) == {
        "Chair v2 is up",
        "Chair v3",
        "And the lamp, geumul",
        "Take shotkit",
    }
    hit = next(h for h in every_chair["hits"] if h["message"]["content"].startswith("Chair v3"))
    assert hit["thread"] == seeded
    assert hit["message"]["sender_handle"] == "builder"

    facets = (await _search(client, ""))["facets"]["ref"]
    assert {b["value"]: b["count"] for b in facets} == {
        "geumul:chair@v2": 1,
        "geumul:chair@v3": 1,
        "geumul:lamp": 1,
        "shotkit:take-12": 1,
    }


@pytest.mark.asyncio
async def test_problems_are_echoed(client, seeded):
    body = await _search(client, "on:never lockfile")
    assert body["scope"]["problems"] == ["on:never"]


# ── the contract ──────────────────────────────────────────────────────────────

_CONTRACT = json.loads(
    (Path(__file__).resolve().parents[2] / "contracts" / "message-search.json").read_text()
)


def test_a_reference_is_matched_as_the_contract_freezes_it():
    assert message_search._REF.pattern == _CONTRACT["reference"]


def test_the_grammar_matches_the_frozen_contract():
    assert list(message_search.FIELDS) == _CONTRACT["fields"]
    assert _CONTRACT["aliases"] == message_search.ALIASES
    assert _CONTRACT["time_keys"] == facet_query._TIME_KEYS
    assert list(facet_query.SORTS) == _CONTRACT["sorts"]
    assert {k: list(v) for k, v in message_search.CLOSED_VALUES.items()} == _CONTRACT[
        "closed_values"
    ]
    assert {f.name for f in message_search.fields({})} == set(_CONTRACT["fields"])


@pytest.mark.asyncio
async def test_every_closed_value_is_one_a_message_can_have(client, seeded):
    """A closed value nothing produces would be documented and never match."""
    produced: dict[str, set[str]] = {}
    for spec in message_search.fields({}):
        if spec.name in message_search.CLOSED_VALUES:
            produced[spec.name] = set()
    body = await _search(client, "")
    for name in produced:
        produced[name] = {b["value"] for b in body["facets"].get(name, [])}
    for name, allowed in message_search.CLOSED_VALUES.items():
        assert produced[name] <= set(allowed), name
