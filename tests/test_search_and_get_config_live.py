"""Live tests for user search, connected account search and MCP config lookup.

They need SCALEKIT_ENV_URL, SCALEKIT_CLIENT_ID and SCALEKIT_CLIENT_SECRET and are
skipped without them. Every test creates the data it searches for and deletes it.
"""

import os
import unittest
import uuid

from basetest import BaseTest

from scalekit.actions.types import GetMcpConfigResponse, SearchConnectedAccountsResponse
from scalekit.common.exceptions import (
    ScalekitBadRequestException,
    ScalekitNotFoundException,
)
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    AuthorizationDetails,
    CreateConnectedAccount,
    OauthToken,
)
from scalekit.v1.mcp.mcp_pb2 import McpConfig, McpConfigConnectionToolMapping
from scalekit.v1.organizations.organizations_pb2 import CreateOrganization
from scalekit.v1.users.users_pb2 import CreateUser

_CREDENTIALS = ("SCALEKIT_ENV_URL", "SCALEKIT_CLIENT_ID", "SCALEKIT_CLIENT_SECRET")
_skip_without_credentials = unittest.skipUnless(
    all(os.environ.get(name) for name in _CREDENTIALS),
    "live test: needs SCALEKIT_ENV_URL, SCALEKIT_CLIENT_ID and SCALEKIT_CLIENT_SECRET",
)


def _ignore_not_found(func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except ScalekitNotFoundException:
        pass


@_skip_without_credentials
class TestUserSearchLive(BaseTest):
    def setUp(self):
        self.token = uuid.uuid4().hex[:12]
        self.org_id = self._create_organization()
        self.email = f"sdk.search.{self.token}@example.com"
        response = self.scalekit_client.users.create_user_and_membership(
            organization_id=self.org_id,
            user=CreateUser(email=self.email),
            send_invitation_email=False,
        )
        self.user_id = response[0].user.id
        self.addCleanup(
            _ignore_not_found, self.scalekit_client.users.delete_user, self.user_id
        )

    def _create_organization(self):
        response = self.scalekit_client.organization.create_organization(
            organization=CreateOrganization(
                display_name=f"SDK search {uuid.uuid4().hex[:8]}",
                external_id=f"ext_{uuid.uuid4().hex}",
            )
        )
        org_id = response[0].organization.id
        self.addCleanup(
            _ignore_not_found,
            self.scalekit_client.organization.delete_organization,
            org_id,
        )
        return org_id

    def test_search_users_by_email_substring(self):
        response, call = self.scalekit_client.users.search_users(self.token)
        self.assertEqual(call.code().name, "OK")
        self.assertIn(self.user_id, [user.id for user in response.users])
        self.assertGreaterEqual(response.total_size, 1)

    def test_search_users_by_user_id(self):
        response, _ = self.scalekit_client.users.search_users(self.user_id)
        self.assertEqual([user.id for user in response.users], [self.user_id])

    def test_search_users_without_match(self):
        response, _ = self.scalekit_client.users.search_users(
            f"no-match-{uuid.uuid4().hex}"
        )
        self.assertEqual(len(response.users), 0)
        self.assertEqual(response.total_size, 0)

    def test_search_users_rejects_a_short_query(self):
        with self.assertRaises(ScalekitBadRequestException):
            self.scalekit_client.users.search_users("ab")

    def test_search_organization_users(self):
        response, call = self.scalekit_client.users.search_organization_users(
            self.org_id, self.token, page_size=5
        )
        self.assertEqual(call.code().name, "OK")
        self.assertEqual([user.id for user in response.users], [self.user_id])

    def test_search_organization_users_of_another_organization(self):
        other_org_id = self._create_organization()
        response, _ = self.scalekit_client.users.search_organization_users(
            other_org_id, self.token
        )
        self.assertEqual(len(response.users), 0)

    def test_search_organization_users_of_a_deleted_organization_is_empty(self):
        deleted_org_id = self._create_organization()
        self.scalekit_client.organization.delete_organization(deleted_org_id)
        response, _ = self.scalekit_client.users.search_organization_users(
            deleted_org_id, self.token
        )
        self.assertEqual(len(response.users), 0)


@_skip_without_credentials
class TestConnectedAccountSearchLive(BaseTest):
    connector = "GMAIL"

    def setUp(self):
        self.token = uuid.uuid4().hex[:12]
        self.identifier = f"sdk-search-{self.token}"
        response = self.scalekit_client.connected_accounts.create_connected_account(
            connector=self.connector,
            identifier=self.identifier,
            connected_account=CreateConnectedAccount(
                authorization_details=AuthorizationDetails(
                    oauth_token=OauthToken(
                        access_token="test_access_token",
                        refresh_token="test_refresh_token",
                        scopes=["read"],
                    )
                )
            ),
        )
        self.account_id = response[0].connected_account.id
        self.addCleanup(
            _ignore_not_found,
            self.scalekit_client.connected_accounts.delete_connected_account,
            connector=self.connector,
            identifier=self.identifier,
        )

    def test_search_by_identifier(self):
        response, call = (
            self.scalekit_client.connected_accounts.search_connected_accounts(
                self.token
            )
        )
        self.assertEqual(call.code().name, "OK")
        matches = [a for a in response.connected_accounts if a.id == self.account_id]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].identifier, self.identifier)

    def test_search_by_account_id(self):
        response, _ = self.scalekit_client.connected_accounts.search_connected_accounts(
            self.account_id
        )
        self.assertEqual([a.id for a in response.connected_accounts], [self.account_id])

    def test_search_rejects_a_short_query(self):
        with self.assertRaises(ScalekitBadRequestException):
            self.scalekit_client.connected_accounts.search_connected_accounts("ab")

    def test_actions_search(self):
        page = self.scalekit_client.actions.search_connected_accounts(
            self.token, page_size=5
        )
        self.assertIsInstance(page, SearchConnectedAccountsResponse)
        matches = [a for a in page.connected_accounts if a.id == self.account_id]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0].identifier, self.identifier)
        self.assertGreaterEqual(page.total_count, 1)

    def test_actions_search_without_match(self):
        page = self.scalekit_client.actions.search_connected_accounts(
            f"no-match-{uuid.uuid4().hex}"
        )
        self.assertEqual(page.connected_accounts, [])
        self.assertEqual(page.total_count, 0)


@_skip_without_credentials
class TestMcpGetConfigLive(BaseTest):
    def setUp(self):
        response = self.scalekit_client.mcp.create_config(
            mcp_config=McpConfig(
                name=f"py-sdk-get-config-{uuid.uuid4().hex[:8]}",
                description="get_config live test",
                connection_tool_mappings=[
                    McpConfigConnectionToolMapping(
                        connection_name="MY_CALENDAR",
                        tools=["googlecalendar_create_event"],
                    )
                ],
            )
        )
        self.config = response[0].config
        self.addCleanup(
            _ignore_not_found,
            self.scalekit_client.mcp.delete_config,
            config_id=self.config.id,
        )

    def test_get_config(self):
        response, call = self.scalekit_client.mcp.get_config(self.config.id)
        self.assertEqual(call.code().name, "OK")
        self.assertEqual(response.config.id, self.config.id)
        self.assertEqual(response.config.name, self.config.name)
        self.assertEqual(
            list(response.config.connection_tool_mappings[0].tools),
            ["googlecalendar_create_event"],
        )

    def test_actions_get_config(self):
        result = self.scalekit_client.actions.mcp.get_config(self.config.id)
        self.assertIsInstance(result, GetMcpConfigResponse)
        self.assertEqual(result.config.id, self.config.id)
        self.assertEqual(result.config.name, self.config.name)
        self.assertEqual(result.config.description, "get_config live test")

    def test_get_deleted_config_is_not_found(self):
        self.scalekit_client.mcp.delete_config(config_id=self.config.id)
        with self.assertRaises(ScalekitNotFoundException):
            self.scalekit_client.mcp.get_config(self.config.id)


if __name__ == "__main__":
    unittest.main()
