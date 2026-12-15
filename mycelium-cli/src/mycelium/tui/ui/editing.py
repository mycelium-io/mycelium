# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Writing in the person's own editor (:func:`..state.draft.editor`), the TUI
set aside meanwhile: the draft's ctrl+g, and ``/memory <key>`` with nothing
written yet."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from mycelium.tui.state import draft

if TYPE_CHECKING:
    from textual.app import App


def edit(app: App, text: str) -> str | None:
    """``text`` as the person left it in their editor, without its last
    newline; None when they have no editor."""
    editor = draft.editor(os.environ, lambda name: shutil.which(name) is not None)
    if editor is None:
        return None
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(text)
        path = Path(f.name)
    try:
        with app.suspend():
            subprocess.run([*shlex.split(editor), str(path)], check=False)  # noqa: S603 - the person's own editor
        return path.read_text(encoding="utf-8").rstrip("\n")
    finally:
        path.unlink(missing_ok=True)
