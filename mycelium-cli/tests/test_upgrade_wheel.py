# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium upgrade`` installs the release's own wheel and nothing else.

``mycelium-cli`` on PyPI is someone else's package, so a wheel that can't be
fetched or installed is a failure that says why, never a reason to install
whatever that name holds.
"""

from __future__ import annotations

import subprocess
import urllib.request
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mycelium.cli import app
from mycelium.commands import install
from mycelium.desktop import supervisor

WHEEL_URL = (
    "https://github.com/mycelium-io/mycelium/releases/download/"
    "v9.9.9/mycelium_cli-9.9.9-py3-none-any.whl"
)


@pytest.fixture
def uv_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Every command the upgrade runs, answered as a failed uv install."""
    monkeypatch.setattr(supervisor, "bundle_dir", lambda: Path("/opt/homebrew/bin"))
    calls: list[list[str]] = []

    def run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 2, "", "error: wheel is not valid")

    monkeypatch.setattr(install.subprocess, "run", run)
    return calls


def _never_names_pypi(calls: list[list[str]], output: str) -> None:
    assert not any(arg.startswith("mycelium-cli") for cmd in calls for arg in cmd)
    assert "pypi" not in output.lower()


def test_a_failed_download_says_which_url_and_installs_nothing(
    monkeypatch: pytest.MonkeyPatch, uv_calls: list[list[str]]
):
    def offline(url: str, _path: str) -> None:
        raise OSError("connection refused")

    monkeypatch.setattr(urllib.request, "urlretrieve", offline)
    result = CliRunner().invoke(app, ["upgrade", "--version", "9.9.9"])

    assert result.exit_code == 1
    assert WHEEL_URL in result.output
    assert "connection refused" in result.output
    assert "mycelium upgrade --version 9.9.9" in result.output
    assert "install.sh" in result.output
    assert uv_calls == []
    _never_names_pypi(uv_calls, result.output)


def test_a_wheel_uv_refuses_shows_uvs_error_and_tries_nothing_else(
    monkeypatch: pytest.MonkeyPatch, uv_calls: list[list[str]]
):
    monkeypatch.setattr(
        urllib.request, "urlretrieve", lambda _url, path: Path(path).write_bytes(b"not a wheel")
    )
    result = CliRunner().invoke(app, ["upgrade", "--version", "v9.9.9"])

    assert result.exit_code == 1
    assert "error: wheel is not valid" in result.output
    assert WHEEL_URL in result.output
    assert len(uv_calls) == 1
    assert uv_calls[0][-2].endswith("mycelium_cli-9.9.9-py3-none-any.whl")
    _never_names_pypi(uv_calls, result.output)
