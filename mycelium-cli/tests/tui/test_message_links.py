# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The TUI finds a message's links as the app does: every case in
``contracts/message-links.json`` exactly, and, over generated prose, no span
starts or ends inside a word, none overlap, and plain words joined by slashes
link nothing (the app's ``message-links.test.ts``)."""

from __future__ import annotations

import json
import random
import time
from pathlib import Path
from typing import Any

import pytest

from mycelium.tui.state.message_links import shapes
from mycelium.tui.state.message_links.find import (
    Known,
    MemoryLink,
    code_span_link,
    is_directive,
    links,
    memory_link,
)

CONTRACT = json.loads(
    (Path(__file__).resolve().parents[3] / "contracts" / "message-links.json").read_text("utf-8")
)


def known(case: dict[str, Any]) -> Known:
    return Known(
        memory_keys=frozenset(case.get("memory_keys", ())),
        threads=frozenset(case.get("threads", ())),
        links=case.get("links", {}),
    )


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["text"])
def test_each_case_finds_exactly_its_spans(case: dict[str, Any]) -> None:
    found = [[span.kind.value, span.text] for span in links(case["text"], known(case))]
    assert found == case["spans"]


@pytest.mark.parametrize("case", CONTRACT["code_spans"], ids=lambda c: c["text"])
def test_a_code_span_links_only_when_it_is_one_key_path_or_thread(case: dict[str, Any]) -> None:
    span = code_span_link(case["text"], known(case))
    assert ([span.kind.value, span.text] if span else None) == case["link"]


def test_every_kind_is_the_contracts() -> None:
    named = {kind for case in CONTRACT["cases"] for kind, _ in case["spans"]}
    assert named == {kind.value for kind in shapes.Kind}


def test_a_span_is_the_text_it_covers() -> None:
    text = "See [[decisions/db]] and https://x.example/a, then ~/code/x."
    assert all(text[s.start : s.end] == s.text for s in links(text))


def test_a_mention_starts_only_where_the_hub_reads_one() -> None:
    # A quote or a square bracket may open any other link, never a mention.
    found = links("“@bob and [@ana] but (@cy)")
    assert [(s.kind, s.text) for s in found] == [(shapes.Kind.MENTION, "@cy")]


def test_a_match_that_cant_link_doesnt_hide_one_inside_it() -> None:
    # The first ``[[`` follows a bracket that closes; the second follows one
    # that opens, so the link starts there.
    assert [s.text for s in links("or][[[decisions/db]]")] == ["[[decisions/db]]"]


def test_a_scheme_that_starts_another_never_matches_short() -> None:
    known_ = Known(links={"pr": "https://a.example/{id}", "prs": "https://b.example/{id}"})
    assert [s.text for s in links("prs:12 and pr:3", known_)] == ["prs:12", "pr:3"]


def test_a_scheme_that_isnt_one_is_never_a_reference() -> None:
    assert links("x(:1", Known(links={"x(": "https://a.example/{id}"})) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[[decisions/db]]", MemoryLink("decisions/db")),
        ("![[views/board]]", MemoryLink("views/board", embed=True)),
        ("[[a|the label]]", MemoryLink("a", "the label")),
        ("[[a#part| ]]", MemoryLink("a")),
        ("myc://decisions/db#why", MemoryLink("decisions/db")),
        ("[[mycelium: stance=accept]]", None),
        ("[[ ]]", None),
        ("[[#part]]", None),
    ],
)
def test_a_memory_link_names_its_key_and_label(text: str, expected: MemoryLink | None) -> None:
    [span] = links(text)
    assert memory_link(span) == expected


def test_only_a_directive_is_one() -> None:
    directive, empty = links("[[mycelium: stance=accept]] [[ ]]")
    assert is_directive(directive)
    assert not is_directive(empty)
    assert not any(is_directive(s) for s in links("myc://a: b and /a: b"))


@pytest.mark.parametrize(
    ("url", "path"),
    [
        ("file:///home/x/a%20b.html", "/home/x/a b.html"),
        ("file://localhost/a", "/a"),
        ("file://elsewhere/a", None),
        ("file:///a%ff", None),
    ],
)
def test_a_file_url_names_a_path_only_on_this_computer(url: str, path: str | None) -> None:
    assert shapes.file_url_path(url) == path


def test_a_long_unbroken_word_is_read_once() -> None:
    # A pasted hash or base64 string: each pattern starts only where a span
    # may, so the engine doesn't try a match from every letter of it.
    words = ["x" * 100_000, "aGVsbG8+/w==" * 8_000, "a/" * 50_000]
    known_ = Known(memory_keys=frozenset({"a/a"}))
    started = time.perf_counter()
    for word in words:
        links(word, known_)
    assert time.perf_counter() - started < 0.25


WORDS = [
    "orb",
    "bead",
    "and",
    "or",
    "read",
    "write",
    "i",
    "o",
    "sure",
    "lets",
    "do",
    "an",
    "whatever",
    "client",
    "server",
    "yes",
    "no",
    "on",
    "off",
]
MARKS = ("", "", "", ",", ".", "!", "?", ";", ":")
LINKS = (
    "@builder",
    "[[decisions/db]]",
    "https://example.com/a/b",
    "build/x.html",
    "~/code/x",
    "/task",
    "julia@example.com",
)


def _is_word(text: str, i: int) -> bool:
    return 0 <= i < len(text) and (text[i].isalnum() or text[i] == "_")


def test_plain_words_joined_by_slashes_link_nothing() -> None:
    pick = random.Random(1)
    for _ in range(500):
        words = [
            "/".join(pick.choice(WORDS) for _ in range(pick.randint(1, 3))) + pick.choice(MARKS)
            for _ in range(pick.randint(3, 10))
        ]
        text = " ".join(words)
        assert links(text) == [], text


def test_no_span_starts_or_ends_inside_a_word_and_none_overlap() -> None:
    pick = random.Random(2)
    for _ in range(500):
        pieces = [
            pick.choice(LINKS) if pick.random() < 0.3 else pick.choice(WORDS)
            for _ in range(pick.randint(4, 11))
        ]
        # Some pieces glued with no space between, so links meet words head on.
        glued = "".join(p if i and pick.random() < 0.2 else f" {p}" for i, p in enumerate(pieces))
        text = glued.strip() + pick.choice(MARKS)
        spans = links(text)
        for span in spans:
            assert not _is_word(text, span.start - 1), f"{text!r} starts {span.text} mid-word"
            assert not _is_word(text, span.end), f"{text!r} ends {span.text} mid-word"
            assert text[span.start : span.end] == span.text
        for before, after in zip(spans, spans[1:], strict=False):
            assert after.start >= before.end, text
