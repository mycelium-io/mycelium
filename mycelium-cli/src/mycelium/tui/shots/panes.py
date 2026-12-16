# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The terminals the shots show: invented, so a shot never reads one off the
machine it runs on (:class:`~..members.Panes`)."""

from __future__ import annotations

from mycelium.tui.data.panes import NOT_HERE, Screen

#: An agent's terminal, made up for the mock's ``dependencies`` room.
SCREENS = {
    ("dependencies", "updater"): "\n".join(
        (
            "> Add a test for a package added after the allow list.",
            "",
            "● Reading tests/test_install_scripts.py",
            "● Editing tests/test_install_scripts.py",
            "  + def test_a_late_package_runs_no_script(registry, build):",
            "  +     build.add_dependency(registry.publish('late-pkg', script=True))",
            "  +     build.install()",
            "  +     assert build.scripts_run() == []",
            "● Running pytest tests/test_install_scripts.py -q",
            "  42 passed in 3.1s",
            "",
            "● The late-package case is covered. A package off the allow list runs no script.",
            "",
            "> ",
        )
    ),
}


class StandIn:
    def here(self, room: str, handle: str) -> bool:
        return (room, handle) in SCREENS

    def screen(self, room: str, handle: str) -> Screen:
        text = SCREENS.get((room, handle))
        return Screen(text) if text is not None else Screen(None, NOT_HERE)
