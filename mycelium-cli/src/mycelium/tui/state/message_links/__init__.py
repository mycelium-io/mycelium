# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Everything a message's text can link to, found in one pass, as the app's
``lib/message-links.ts`` finds it.

:func:`.find.links` reads a run of prose once and returns the spans in it that
link somewhere, each with its kind, never overlapping. The chat draws from
them and a message's Enter menu offers them. Both sides run the cases in
``contracts/message-links.json``.

The shapes each kind matches are in :mod:`.shapes`. The rules that decide
between them are in :mod:`.find`.
"""
