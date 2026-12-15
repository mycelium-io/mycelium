# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Mycelium Contributors

"""Search everything: one ranked list of rooms, members, episodes, memories and
messages (``GET /search``), as the app's search (``/``) asks it.

The query's scope (``#room``, ``@handle``, ``memory:``, ``kind:``) is read by
the hub, not here, and comes back on the answer, so a caller draws the scope
the search ran under (``app/services/search_query.py``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from mycelium.client import answered

if TYPE_CHECKING:
    from mycelium_backend_client import Client
    from mycelium_backend_client.models import SearchResponse

#: As many as the app's search shows.
LIMIT = 20


def everything(
    client: Client, query: str, *, viewer: str | None = None, limit: int = LIMIT
) -> SearchResponse:
    """What matches ``query``, best first; with ``viewer``, their private
    rooms are searched too."""
    from mycelium_backend_client.api.search import search_everything_api_search_get as search_api
    from mycelium_backend_client.models import SearchResponse
    from mycelium_backend_client.types import UNSET

    resp = search_api.sync_detailed(
        client=client, q=query, limit=limit, viewer=viewer if viewer is not None else UNSET
    )
    return answered(resp, SearchResponse)
