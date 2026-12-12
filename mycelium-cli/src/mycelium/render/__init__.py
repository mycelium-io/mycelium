# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""``mycelium-render`` blocks: commands in a memory, run once on save.

A memory's markdown can hold fenced ``mycelium-render`` blocks. When the
agent saves it, each block runs once on the agent's own machine, in its
checkout, and what it produced is frozen beside the source with the facts of
the run. Opening the memory later runs nothing, and neither the hub nor the
app ever runs a block.
"""
