from typing import List, Optional

import grpc

from scalekit._convert import require
from scalekit.core import CoreClient
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    CreateConnectedAccount,
    CreateConnectedAccountRequest,
    CreateConnectedAccountResponse,
    DeleteConnectedAccountRequest,
    DeleteConnectedAccountResponse,
    GetConnectedAccountByIdentifierRequest,
    GetConnectedAccountByIdentifierResponse,
    GetMagicLinkForConnectedAccountRequest,
    GetMagicLinkForConnectedAccountResponse,
    ListConnectedAccountsRequest,
    ListConnectedAccountsResponse,
    SearchConnectedAccountsRequest,
    SearchConnectedAccountsResponse,
    UpdateConnectedAccount,
    UpdateConnectedAccountRequest,
    UpdateConnectedAccountResponse,
    VerifyConnectedAccountUserRequest,
    VerifyConnectedAccountUserResponse,
)
from scalekit.v1.connected_accounts.connected_accounts_pb2_grpc import ConnectedAccountServiceStub


class ConnectedAccountsClient:
    """Class definition for Connected Accounts Client"""

    def __init__(self, core_client: CoreClient):
        """
        Initializer for Connected Accounts Client

        :param core_client    : CoreClient Object
        :type                 : ``` obj ```
        :returns
            None
        """
        self.core_client = core_client
        self.connected_accounts_service = ConnectedAccountServiceStub(
            self.core_client.grpc_secure_channel
        )

    def list_connected_accounts(
        self,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None,
        connector: Optional[str] = None,
        identifier: Optional[str] = None,
        provider: Optional[str] = None,
        page_size: Optional[int] = None,
        page_token: Optional[str] = None,
        connection_names: Optional[List[str]] = None,
        query: Optional[str] = None,
        is_org_wide_credential: Optional[bool] = None,
    ) -> ListConnectedAccountsResponse:
        """
        Method to list connected accounts for a user

        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connector        : Connector identifier (optional)
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector (optional)
        :type                   : ``` str ```
        :param provider         : Provider name (optional)
        :type                   : ``` str ```
        :param page_size        : Number of results per page (optional)
        :type                   : ``` int ```
        :param page_token       : Page token for pagination (optional)
        :type                   : ``` str ```
        :param connection_names : Filter results to only connected accounts belonging to these
                                  connection names (optional). Each entry is the slug name of
                                  a connector, e.g. ``["github", "google-calendar"]``.
        :type                   : ``` List[str] ```
        :param query            : Text to search for (optional, up to 100 characters). Matches
                                  anywhere in the account identifier, the provider, the
                                  connection name and the provider's display name, ignoring
                                  case. When ``query`` is given, only ``connector`` (and the
                                  paging options) narrow the search; ``identifier``,
                                  ``provider``, ``connection_names`` and
                                  ``is_org_wide_credential`` are not applied, so use those
                                  without ``query``.
        :type                   : ``` str ```
        :param is_org_wide_credential : For connections that share one credential across the
                                  organization: ``True`` returns only the account that holds
                                  that shared credential, ``False`` returns only the per-user
                                  accounts. Leave as ``None`` to return both (optional).
        :type                   : ``` bool ```

        :returns:
            List Connected Accounts Response
        """
        request = ListConnectedAccountsRequest(
            organization_id=organization_id,
            user_id=user_id,
            connector=connector,
            identifier=identifier,
            provider=provider,
            page_size=page_size,
            page_token=page_token,
            query=query,
            is_org_wide_credential=is_org_wide_credential,
        )
        if connection_names:
            request.connection_names.extend(connection_names)
        return self.core_client.grpc_exec(
            self.connected_accounts_service.ListConnectedAccounts.with_call,
            request,
        )

    def search_connected_accounts(
        self,
        query: str,
        *,
        connection_id: str | None = None,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> tuple[SearchConnectedAccountsResponse, grpc.Call]:
        """Search the connected accounts of the environment.

        ``query`` matches, ignoring case, anywhere in the account identifier, the
        provider, the connection name and the provider's display name, or matches
        a whole connected account ID (``ca_...``) exactly. Results never include
        credentials. No match returns an empty ``connected_accounts`` list.

        Args:
            query: Text to search for, 3 to 200 characters (checked by the server).
            connection_id: Only return accounts of this connection, e.g.
                ``"conn_123"``.
            page_size: Accounts per page, at most 30. The server returns 10 when it
                is omitted.
            page_token: ``next_page_token`` (or ``prev_page_token``) of a previous
                response, to fetch that page.

        Returns:
            The ``(response, call)`` tuple, like the other methods of this client.
            ``response.connected_accounts`` holds the matches,
            ``response.total_size`` the total number of matches, and
            ``response.next_page_token`` / ``response.prev_page_token`` the
            neighbouring pages (empty when there are none).

        Raises:
            ValueError: ``query`` is empty. Raised before any request is sent.
            ScalekitBadRequestException: ``query`` is shorter than 3 or longer than
                200 characters, ``connection_id`` is not a valid connection ID,
                ``page_size`` is above 30, or ``page_token`` is not a token the
                server returned.

        Example:
            response, _ = client.connected_accounts.search_connected_accounts(
                "gmail", page_size=20
            )
            for account in response.connected_accounts:
                print(account.id, account.connector, account.identifier)
        """
        require("query", query)
        request = SearchConnectedAccountsRequest(query=query)
        if connection_id is not None:
            request.connection_id = connection_id
        if page_size is not None:
            request.page_size = page_size
        if page_token is not None:
            request.page_token = page_token
        return self.core_client.grpc_exec(
            self.connected_accounts_service.SearchConnectedAccounts.with_call,
            request,
        )

    def create_connected_account(
        self,
        connector: str,
        identifier: str,
        connected_account: CreateConnectedAccount,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> CreateConnectedAccountResponse:
        """
        Method to create a connected account

        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connector        : Connector identifier
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector
        :type                   : ``` str ```
        :param connected_account: Connected account details
        :type                   : ``` CreateConnectedAccount ```

        :returns:
            Create Connected Account Response
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.CreateConnectedAccount.with_call,
            CreateConnectedAccountRequest(
                organization_id=organization_id,
                user_id=user_id,
                connector=connector,
                identifier=identifier,
                connected_account=connected_account
            ),
        )

    def update_connected_account(
        self,
        connector: str,
        identifier: str,
        connected_account: UpdateConnectedAccount,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None,
        connected_account_id: Optional[str] = None
    ) -> UpdateConnectedAccountResponse:
        """
        Method to update a connected account

        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connector        : Connector identifier
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector
        :type                   : ``` str ```
        :param connected_account: Updated connected account details
        :type                   : ``` UpdateConnectedAccount ```
        :param connected_account_id : ID of the connected account to update
        :type                   : ``` str ```

        :returns:
            Update Connected Account Response
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.UpdateConnectedAccount.with_call,
            UpdateConnectedAccountRequest(
                organization_id=organization_id,
                user_id=user_id,
                connector=connector,
                identifier=identifier,
                connected_account=connected_account,
                id=connected_account_id
            ),
        )

    def delete_connected_account(
        self,
        connector: str,
        identifier: str,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None,
        connected_account_id: Optional[str] = None
    ) -> DeleteConnectedAccountResponse:
        """
        Method to delete a connected account

        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connector        : Connector identifier
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector
        :type                   : ``` str ```
        :param connected_account_id : ID of the connected account to delete
        :type                   : ``` str ```

        :returns:
            Delete Connected Account Response
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.DeleteConnectedAccount.with_call,
            DeleteConnectedAccountRequest(
                organization_id=organization_id,
                user_id=user_id,
                connector=connector,
                identifier=identifier,
                id=connected_account_id
            ),
        )

    def get_magic_link_for_connected_account(
        self,
        connector: str,
        identifier: str,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None,
        connected_account_id: Optional[str] = None,
        state: Optional[str] = None,
        user_verify_url: Optional[str] = None
    ) -> GetMagicLinkForConnectedAccountResponse:
        """
        Method to get magic link for a connected account

        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connector        : Connector identifier
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector
        :type                   : ``` str ```
        :param connected_account_id : ID of the connected account
        :type                   : ``` str ```
        :param state            : Opaque state value passed through to the user verify redirect URL query params
        :type                   : ``` str ```
        :param user_verify_url  : B2B app's user verify redirect URL
        :type                   : ``` str ```

        :returns:
            Get Magic Link For Connected Account Response
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.GetMagicLinkForConnectedAccount.with_call,
            GetMagicLinkForConnectedAccountRequest(
                organization_id=organization_id,
                user_id=user_id,
                connector=connector,
                identifier=identifier,
                id=connected_account_id,
                state=state,
                user_verify_url=user_verify_url
            ),
        )

    def get_connected_account_by_identifier(
        self,
        connector: str,
        identifier: str,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None,
        connected_account_id: Optional[str] = None
    ) -> GetConnectedAccountByIdentifierResponse:
        """
        Method to get connected account by identifier

        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connector        : Connector identifier
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector
        :type                   : ``` str ```
        :param connected_account_id : ID of the connected account
        :type                   : ``` str ```

        :returns:
            Get Connected Account By Identifier Response
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.GetConnectedAccountAuth.with_call,
            GetConnectedAccountByIdentifierRequest(
                organization_id=organization_id,
                user_id=user_id,
                connector=connector,
                identifier=identifier,
                id=connected_account_id
            ),
        )

    def get_connected_account_details_by_identifier(
        self,
        connector: str,
        identifier: str,
        organization_id: Optional[str] = None,
        user_id: Optional[str] = None,
        connected_account_id: Optional[str] = None
    ) -> GetConnectedAccountByIdentifierResponse:
        """
        Method to get connected account details (without auth credentials) by identifier

        :param connector        : Connector identifier
        :type                   : ``` str ```
        :param identifier       : Identifier for the connector
        :type                   : ``` str ```
        :param organization_id  : Organization ID
        :type                   : ``` str ```
        :param user_id          : User ID
        :type                   : ``` str ```
        :param connected_account_id : ID of the connected account
        :type                   : ``` str ```

        :returns:
            Get Connected Account By Identifier Response (without auth credentials)
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.GetConnectedAccountDetails.with_call,
            GetConnectedAccountByIdentifierRequest(
                organization_id=organization_id,
                user_id=user_id,
                connector=connector,
                identifier=identifier,
                id=connected_account_id
            ),
        )

    def verify_connected_account_user(
        self,
        auth_request_id: str,
        identifier: str
    ) -> VerifyConnectedAccountUserResponse:
        """
        Method to verify a connected account user after OAuth callback

        :param auth_request_id  : Auth request ID as base64url-encoded opaque token from the
                                  user verify redirect URL query params
        :type                   : ``` str ```
        :param identifier       : Current logged in user's connected account identifier
        :type                   : ``` str ```

        :returns:
            Verify Connected Account User Response
        """
        return self.core_client.grpc_exec(
            self.connected_accounts_service.VerifyConnectedAccountUser.with_call,
            VerifyConnectedAccountUserRequest(
                auth_request_id=auth_request_id,
                identifier=identifier
            ),
        )
