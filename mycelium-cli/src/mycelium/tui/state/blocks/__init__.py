# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's ``mycelium-render`` blocks, as the TUI holds them.

An agent writes a ``mycelium-render`` fence in a memory. A frozen type
(:mod:`.model`) is run once by ``memory set`` on the agent's own checkout,
which keeps the command, the run's facts and what came out in the memory's
frontmatter; the TUI runs nothing and only draws it. An interactive type
(:mod:`.interactive`) runs nothing at all: the agent writes it, and a
reader ticks it or files it. Every block is matched to its fence by the
fence's text, so moving one around keeps the match.
"""
