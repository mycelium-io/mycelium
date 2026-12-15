# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""What the composer completes as you type, as the app's composer does it
(``room-chat-box.tsx``): ``@`` for a member (:mod:`.mentions`), and ``[[``
for a memory and ``/`` for a skill (:mod:`.references`). :mod:`.typing` finds
which is being typed at the cursor and puts a pick in its place.

The app's ``/`` also offers its commands (``/task``, ``/agent``, ...), which
run rather than insert text. The TUI runs none of them, so it doesn't offer
them: a ``/task`` it can't run would go out as a plain message.
"""
