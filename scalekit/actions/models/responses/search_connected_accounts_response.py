"""Response model of ``client.actions.search_connected_accounts``."""

from __future__ import annotations

from scalekit.actions.models.responses.list_connected_accounts_response import (
    ConnectedAccountForList,
    ListConnectedAccountsResponse,
)
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    SearchConnectedAccountsResponse as ProtoSearchConnectedAccountsResponse,
)


class SearchConnectedAccountsResponse(ListConnectedAccountsResponse):
    """One page of connected accounts matching a search.

    It has the same fields as :class:`ListConnectedAccountsResponse`, so code
    that reads a list response also reads a search response:

    - ``connected_accounts``: the matching accounts (never with credentials).
    - ``total_count``: total number of matches across all pages; ``0`` when
      nothing matches. The API and the other Scalekit SDKs call it
      ``total_size``, which is also accepted when constructing the model and
      used by ``model_dump(by_alias=True)``.
    - ``next_page_token``: pass it as ``page_token`` to get the next page;
      ``None`` on the last page.
    - ``previous_page_token``: the same for the previous page; ``None`` on the
      first page. The API calls it ``prev_page_token`` (accepted as an alias
      like ``total_size``).
    """

    @classmethod
    def from_proto(
        cls, proto_response: ProtoSearchConnectedAccountsResponse
    ) -> SearchConnectedAccountsResponse:
        """Create the model from the protobuf ``SearchConnectedAccountsResponse``.

        Args:
            proto_response: The protobuf message returned by the API.

        Returns:
            The SDK model. Empty page tokens become ``None``; ``total_count`` is
            always set.
        """
        # total_size and prev_page_token are the aliases of total_count and
        # previous_page_token, the names the model's constructor declares.
        return cls(
            connected_accounts=[
                ConnectedAccountForList.from_proto(account)
                for account in proto_response.connected_accounts
            ],
            total_size=proto_response.total_size,
            next_page_token=proto_response.next_page_token or None,
            prev_page_token=proto_response.prev_page_token or None,
        )
