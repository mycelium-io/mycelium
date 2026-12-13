# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's blocks drawn in place of their fences (:mod:`..state.blocks`).

A frozen block reads like a code block, on the same background
(:mod:`.frame`): a caption with the command and the type, what the run
found, then a dim byline of where and when it ran. :mod:`.draw` picks how
its body is drawn by its type. A check or a follow-up is a row a reader
acts on (:mod:`.interactive`).
"""
