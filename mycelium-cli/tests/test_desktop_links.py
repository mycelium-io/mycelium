# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The person's own ``[links]``, as the desktop app reads them."""

from __future__ import annotations

import os
from pathlib import Path

from mycelium.desktop.links import Links, read_links


def test_an_http_or_https_address_with_an_id_is_used() -> None:
    links, problems = read_links(
        {
            "geumul": "http://127.0.0.1:5180/a/{id}",
            "tracker": "https://tracker.example.com/issue/{id}?from=chat",
        }
    )
    assert links == {
        "geumul": "http://127.0.0.1:5180/a/{id}",
        "tracker": "https://tracker.example.com/issue/{id}?from=chat",
    }
    assert problems == []


def test_any_other_address_is_refused_and_says_why() -> None:
    links, problems = read_links(
        {
            "run": "javascript:alert('{id}')",
            "disk": "file:///Users/me/{id}",
            "bare": "/a/{id}",
            "noid": "https://example.com/a",
            "count": 3,
            "ok": "https://example.com/{id}",
        }
    )
    assert links == {"ok": "https://example.com/{id}"}
    assert [p.split(":")[0] for p in problems] == ["run", "disk", "bare", "noid", "count"]
    assert "only an http or https address" in problems[0]
    assert "needs {id}" in problems[3]


def test_a_scheme_must_be_a_plain_word_that_means_nothing_else_already() -> None:
    links, problems = read_links(
        {
            "Tracker": "https://example.com/{id}",
            "a b": "https://example.com/{id}",
            "https": "https://example.com/{id}",
            "myc": "https://example.com/{id}",
        }
    )
    assert links == {}
    assert len(problems) == 4


def test_a_section_of_the_wrong_shape_links_nothing() -> None:
    assert read_links(None) == ({}, [])
    links, problems = read_links("https://example.com/{id}")
    assert links == {}
    assert problems


def _write(path: Path, text: str, mtime: float) -> None:
    path.write_text(text, encoding="utf-8")
    os.utime(path, (mtime, mtime))


def test_the_file_is_read_again_when_it_changes(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    links = Links(config)
    # No file yet: the app is told once that there are no links.
    assert links.tick() is True
    assert links.snapshot()["links"] == {}
    assert links.tick() is False

    _write(config, '[links]\ngeumul = "http://127.0.0.1:5180/a/{id}"\n', 1000)
    assert links.tick() is True
    assert links.snapshot() == {
        "type": "links",
        "config": str(config),
        "links": {"geumul": "http://127.0.0.1:5180/a/{id}"},
        "problems": [],
    }
    assert links.tick() is False

    _write(config, '[links]\ngeumul = "ftp://127.0.0.1/{id}"\n', 2000)
    assert links.tick() is True
    snap = links.snapshot()
    assert snap["links"] == {}
    assert snap["problems"][0].startswith("geumul: ")


def test_a_file_that_doesnt_parse_links_nothing_and_says_why(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    _write(config, "[links\n", 1000)
    links = Links(config)
    assert links.tick() is True
    assert links.snapshot()["links"] == {}
    assert "isn't valid" in links.snapshot()["problems"][0]
