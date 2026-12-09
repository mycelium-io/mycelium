# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium tui`` without Textual says how to add it, from the release's own wheel."""

from __future__ import annotations

from mycelium.commands.install import release_wheel_url
from mycelium.commands.tui import install_hint


def test_the_hint_installs_the_running_versions_release_wheel() -> None:
    url = "https://github.com/mycelium-io/mycelium/releases/download/v3.2.0/mycelium_cli-3.2.0-py3-none-any.whl"
    assert release_wheel_url("3.2.0") == url
    hint = install_hint("3.2.0")
    assert f'"mycelium-cli[tui] @ {url}"' in hint
    # Never the bare name: on PyPI it's someone else's package.
    assert "'mycelium-cli[tui]'" not in hint


def test_upgrade_and_the_hint_name_the_same_wheel() -> None:
    assert release_wheel_url("3.2.0", "v3.2.0") == release_wheel_url("3.2.0")
