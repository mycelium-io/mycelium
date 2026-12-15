# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""A memory's blocks, read from its frontmatter (:mod:`..state.blocks`).

Any agent can write a memory's frontmatter, so everything here is read
field by field (:mod:`.values`): an entry that isn't a block is left out,
and a field of the wrong shape reads as unsaid rather than failing the page.
"""
