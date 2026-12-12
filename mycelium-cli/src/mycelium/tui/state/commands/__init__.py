# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""The composer's ``/`` commands, as the app's composer runs them: a command
is the first word of a message, and runs rather than posts.

- :mod:`.signatures`: what each takes, where the cursor is among its
  arguments, and which one is missing.
- :mod:`.capture`: how ``/task`` reads its line (the board's capture grammar).
- :mod:`.schedule`: how ``/schedule`` reads its line, and what it saves.
- :mod:`.keys`: where ``/memory`` and ``/thread`` write.
- :mod:`.machines`: which machine ``/agent`` starts on, and with what.
- :mod:`.choices`: the values an argument offers as it's typed.
- :mod:`.plans`: what a whole line does, or why it can't.

Every rule the app has its own copy of is frozen in
``contracts/composer-commands.json`` and asserted on both sides.
"""
