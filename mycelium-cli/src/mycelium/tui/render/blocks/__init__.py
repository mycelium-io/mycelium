# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's blocks drawn in place of their fences (:mod:`..state.blocks`).

A frozen block reads like a code block, on the same background
(:mod:`.frame`): what the run found, a plain label only where the content
needs one, and how long ago it ran, faint. :mod:`.draw` picks how
its body is drawn by its type. A check or a follow-up is a row a reader
acts on (:mod:`.interactive`).
"""
