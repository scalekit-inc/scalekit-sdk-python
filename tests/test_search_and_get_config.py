"""Offline tests for user search, connected account search and MCP config lookup.

No network: the service stubs are mocks, and error mapping runs through a CoreClient
built without connecting.
"""

import unittest
from unittest.mock import MagicMock

from grpc import StatusCode
from test_sk819_retry_behavior import _make_core_client, _make_rpc_error

from scalekit._convert import enum_name
from scalekit.actions.actions import ActionClient
from scalekit.actions.models.mcp_config import McpConfig
from scalekit.actions.types import (
    CreateMcpConfigResponse,
    GetMcpConfigResponse,
    ListConnectedAccountsResponse,
    ListMcpConfigsResponse,
    SearchConnectedAccountsResponse,
)
from scalekit.common.exceptions import (
    ScalekitBadRequestException,
    ScalekitNotFoundException,
)
from scalekit.connected_accounts import ConnectedAccountsClient
from scalekit.mcp import McpClient
from scalekit.users import UserClient
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    ConnectedAccountForList as ProtoConnectedAccountForList,
)
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    ConnectorStatus,
    ConnectorType,
    SearchConnectedAccountsRequest,
)
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    ListConnectedAccountsResponse as ProtoListConnectedAccountsResponse,
)
from scalekit.v1.connected_accounts.connected_accounts_pb2 import (
    SearchConnectedAccountsResponse as ProtoSearchConnectedAccountsResponse,
)
from scalekit.v1.mcp.mcp_pb2 import (
    CreateMcpConfigResponse as ProtoCreateMcpConfigResponse,
)
from scalekit.v1.mcp.mcp_pb2 import (
    GetMcpConfigRequest,
    ToolExposure,
)
from scalekit.v1.mcp.mcp_pb2 import (
    GetMcpConfigResponse as ProtoGetMcpConfigResponse,
)
from scalekit.v1.mcp.mcp_pb2 import (
    ListMcpConfigsResponse as ProtoListMcpConfigsResponse,
)
from scalekit.v1.mcp.mcp_pb2 import (
    McpConfig as ProtoMcpConfig,
)
from scalekit.v1.mcp.mcp_pb2 import (
    McpConfigConnectionToolMapping as ProtoMapping,
)
from scalekit.v1.users.users_pb2 import (
    SearchOrganizationUsersRequest,
    SearchOrganizationUsersResponse,
    SearchUsersRequest,
    SearchUsersResponse,
    User,
)


def _with_mock_core(client_cls, service_attr, response):
    """A service client whose grpc_exec is a mock returning ``(response, call)``."""
    core = MagicMock()
    core.grpc_exec.return_value = (response, MagicMock())
    client = client_cls.__new__(client_cls)
    client.core_client = core
    setattr(client, service_attr, MagicMock())
    return client, core


def _with_failing_rpc(client_cls, service_attr, rpc_name, error):
    """A service client on a real (offline) CoreClient whose RPC raises ``error``."""
    client = client_cls.__new__(client_cls)
    client.core_client = _make_core_client()
    service = MagicMock()
    getattr(service, rpc_name).with_call.side_effect = error
    setattr(client, service_attr, service)
    return client, getattr(service, rpc_name).with_call


class TestSearchUsers(unittest.TestCase):
    def setUp(self):
        self.client, self.core = _with_mock_core(
            UserClient,
            "user_service",
            SearchUsersResponse(total_size=1, users=[User(id="usr_1")]),
        )

    def _sent(self):
        func, request = self.core.grpc_exec.call_args.args
        return func, request

    def test_sends_query_to_search_users(self):
        response, _ = self.client.search_users("@example.com")
        func, request = self._sent()
        self.assertIs(func, self.client.user_service.SearchUsers.with_call)
        self.assertIsInstance(request, SearchUsersRequest)
        self.assertEqual(request.query, "@example.com")
        self.assertEqual(request.page_size, 0)
        self.assertEqual(request.page_token, "")
        self.assertEqual(response.users[0].id, "usr_1")

    def test_sends_paging_options(self):
        self.client.search_users("jane", page_size=25, page_token="tok_2")
        _, request = self._sent()
        self.assertEqual(request.page_size, 25)
        self.assertEqual(request.page_token, "tok_2")

    def test_query_is_sent_unchanged(self):
        self.client.search_users("  Jane  ")
        self.assertEqual(self._sent()[1].query, "  Jane  ")

    def test_paging_options_are_keyword_only(self):
        with self.assertRaises(TypeError):
            self.client.search_users("jane", 10)  # type: ignore[misc]
        self.core.grpc_exec.assert_not_called()

    def test_empty_query_raises_before_any_request(self):
        for query in ("", None):
            with self.assertRaisesRegex(ValueError, "query is required"):
                self.client.search_users(query)  # type: ignore[arg-type]
        self.core.grpc_exec.assert_not_called()

    def test_short_query_is_left_to_the_server(self):
        self.client.search_users("ab")
        self.assertEqual(self._sent()[1].query, "ab")


class TestSearchOrganizationUsers(unittest.TestCase):
    def setUp(self):
        self.client, self.core = _with_mock_core(
            UserClient, "user_service", SearchOrganizationUsersResponse()
        )

    def test_sends_organization_and_query(self):
        response, _ = self.client.search_organization_users(
            "org_1", "jane", page_size=5, page_token="tok"
        )
        func, request = self.core.grpc_exec.call_args.args
        self.assertIs(func, self.client.user_service.SearchOrganizationUsers.with_call)
        self.assertIsInstance(request, SearchOrganizationUsersRequest)
        self.assertEqual(
            (
                request.organization_id,
                request.query,
                request.page_size,
                request.page_token,
            ),
            ("org_1", "jane", 5, "tok"),
        )
        self.assertEqual(list(response.users), [])

    def test_omitted_paging_options_stay_default(self):
        self.client.search_organization_users("org_1", "jane")
        request = self.core.grpc_exec.call_args.args[1]
        self.assertEqual((request.page_size, request.page_token), (0, ""))

    def test_paging_options_are_keyword_only(self):
        with self.assertRaises(TypeError):
            self.client.search_organization_users("org_1", "jane", 10)  # type: ignore[misc]

    def test_empty_organization_or_query_raises_before_any_request(self):
        with self.assertRaisesRegex(ValueError, "organization_id is required"):
            self.client.search_organization_users("", "jane")
        with self.assertRaisesRegex(ValueError, "query is required"):
            self.client.search_organization_users("org_1", "")
        self.core.grpc_exec.assert_not_called()


class TestUserSearchErrors(unittest.TestCase):
    def test_invalid_argument_is_bad_request_and_not_retried(self):
        client, rpc = _with_failing_rpc(
            UserClient,
            "user_service",
            "SearchUsers",
            _make_rpc_error(StatusCode.INVALID_ARGUMENT, message="query too short"),
        )
        with self.assertRaises(ScalekitBadRequestException):
            client.search_users("ab")
        self.assertEqual(rpc.call_count, 1)

    def test_organization_search_invalid_argument_is_bad_request(self):
        client, rpc = _with_failing_rpc(
            UserClient,
            "user_service",
            "SearchOrganizationUsers",
            _make_rpc_error(StatusCode.INVALID_ARGUMENT, message="query too short"),
        )
        with self.assertRaises(ScalekitBadRequestException):
            client.search_organization_users("org_1", "ab")
        self.assertEqual(rpc.call_count, 1)


class TestSearchConnectedAccountsClient(unittest.TestCase):
    def setUp(self):
        self.client, self.core = _with_mock_core(
            ConnectedAccountsClient,
            "connected_accounts_service",
            ProtoSearchConnectedAccountsResponse(),
        )

    def test_sends_query_and_options(self):
        self.client.search_connected_accounts(
            "gmail", connection_id="conn_1", page_size=20, page_token="tok"
        )
        func, request = self.core.grpc_exec.call_args.args
        self.assertIs(
            func,
            self.client.connected_accounts_service.SearchConnectedAccounts.with_call,
        )
        self.assertIsInstance(request, SearchConnectedAccountsRequest)
        self.assertEqual(
            (
                request.query,
                request.connection_id,
                request.page_size,
                request.page_token,
            ),
            ("gmail", "conn_1", 20, "tok"),
        )

    def test_omitted_options_stay_default(self):
        self.client.search_connected_accounts("gmail")
        request = self.core.grpc_exec.call_args.args[1]
        self.assertEqual(
            (request.connection_id, request.page_size, request.page_token), ("", 0, "")
        )

    def test_options_are_keyword_only(self):
        with self.assertRaises(TypeError):
            self.client.search_connected_accounts("gmail", "conn_1")  # type: ignore[misc]

    def test_empty_query_raises_before_any_request(self):
        with self.assertRaisesRegex(ValueError, "query is required"):
            self.client.search_connected_accounts("")
        self.core.grpc_exec.assert_not_called()

    def test_invalid_argument_is_bad_request_and_not_retried(self):
        client, rpc = _with_failing_rpc(
            ConnectedAccountsClient,
            "connected_accounts_service",
            "SearchConnectedAccounts",
            _make_rpc_error(StatusCode.INVALID_ARGUMENT, message="query too short"),
        )
        with self.assertRaises(ScalekitBadRequestException):
            client.search_connected_accounts("ab")
        self.assertEqual(rpc.call_count, 1)


class TestActionsSearchConnectedAccounts(unittest.TestCase):
    def setUp(self):
        self.connected_accounts = MagicMock()
        self.actions = ActionClient(MagicMock(), self.connected_accounts)

    def _returns(self, proto_response):
        self.connected_accounts.search_connected_accounts.return_value = (
            proto_response,
            MagicMock(),
        )

    def test_forwards_arguments(self):
        self._returns(ProtoSearchConnectedAccountsResponse())
        self.actions.search_connected_accounts(
            "gmail", connection_id="conn_1", page_size=20, page_token="tok"
        )
        call = self.connected_accounts.search_connected_accounts.call_args
        self.assertEqual(call.args, ("gmail",))
        self.assertEqual(
            call.kwargs,
            {"connection_id": "conn_1", "page_size": 20, "page_token": "tok"},
        )

    def test_converts_the_response(self):
        self._returns(
            ProtoSearchConnectedAccountsResponse(
                connected_accounts=[
                    ProtoConnectedAccountForList(
                        id="ca_1",
                        identifier="user@example.com",
                        provider="google",
                        connector="gmail",
                        status=ConnectorStatus.ACTIVE,
                        authorization_type=ConnectorType.OAUTH,
                        connection_id="conn_1",
                    )
                ],
                total_size=41,
                next_page_token="next",
                prev_page_token="prev",
            )
        )
        page = self.actions.search_connected_accounts("gmail")
        self.assertIsInstance(page, SearchConnectedAccountsResponse)
        self.assertIsInstance(page, ListConnectedAccountsResponse)
        account = page.connected_accounts[0]
        self.assertEqual(
            (
                account.id,
                account.identifier,
                account.connector,
                account.status,
                account.authorization_type,
                account.connection_id,
            ),
            ("ca_1", "user@example.com", "gmail", "ACTIVE", "OAUTH", "conn_1"),
        )
        self.assertIsNone(account.token_expires_at)
        self.assertEqual(page.total_count, 41)
        self.assertEqual(page.next_page_token, "next")
        self.assertEqual(page.previous_page_token, "prev")
        dumped = page.model_dump(by_alias=True)
        self.assertEqual(
            (dumped["total_size"], dumped["prev_page_token"]), (41, "prev")
        )

    def test_no_match_is_an_empty_page(self):
        self._returns(ProtoSearchConnectedAccountsResponse())
        page = self.actions.search_connected_accounts("nothing-matches")
        self.assertEqual(page.connected_accounts, [])
        self.assertEqual(page.total_count, 0)
        self.assertIsNone(page.next_page_token)
        self.assertIsNone(page.previous_page_token)

    def test_options_are_keyword_only(self):
        with self.assertRaises(TypeError):
            self.actions.search_connected_accounts("gmail", "conn_1")  # type: ignore[misc]

    def test_empty_query_raises_before_any_request(self):
        with self.assertRaisesRegex(ValueError, "query is required"):
            self.actions.search_connected_accounts("")
        self.connected_accounts.search_connected_accounts.assert_not_called()

    def test_invalid_argument_propagates_as_bad_request(self):
        connected_accounts, rpc = _with_failing_rpc(
            ConnectedAccountsClient,
            "connected_accounts_service",
            "SearchConnectedAccounts",
            _make_rpc_error(StatusCode.INVALID_ARGUMENT, message="query too short"),
        )
        actions = ActionClient(MagicMock(), connected_accounts)
        with self.assertRaises(ScalekitBadRequestException):
            actions.search_connected_accounts("ab")
        self.assertEqual(rpc.call_count, 1)


class TestUnknownConnectedAccountEnums(unittest.TestCase):
    """Enum values newer than this SDK are kept as their number instead of raising."""

    def _account(self, **fields):
        return ProtoConnectedAccountForList(id="ca_1", **fields)

    def test_list_response_with_unknown_status_and_type(self):
        proto = ProtoListConnectedAccountsResponse(
            connected_accounts=[self._account(status=999, authorization_type=998)]
        )
        account = ListConnectedAccountsResponse.from_proto(proto).connected_accounts[0]
        self.assertEqual(account.status, "999")
        self.assertEqual(account.authorization_type, "998")

    def test_search_response_with_unknown_status(self):
        proto = ProtoSearchConnectedAccountsResponse(
            connected_accounts=[
                self._account(status=999, authorization_type=ConnectorType.API_KEY)
            ]
        )
        account = SearchConnectedAccountsResponse.from_proto(proto).connected_accounts[
            0
        ]
        self.assertEqual(account.status, "999")
        self.assertEqual(account.authorization_type, "API_KEY")

    def test_unset_enums_stay_none(self):
        proto = ProtoListConnectedAccountsResponse(connected_accounts=[self._account()])
        account = ListConnectedAccountsResponse.from_proto(proto).connected_accounts[0]
        self.assertIsNone(account.status)
        self.assertIsNone(account.authorization_type)


def _proto_config():
    return ProtoMcpConfig(
        id="cfg_1",
        name="meeting-manager",
        description="Summarize mail",
        mcp_server_url="https://example.com/mcp/cfg_1",
        tool_exposure=ToolExposure.DIRECT,
        connection_tool_mappings=[
            ProtoMapping(connection_name="gmail", tools=["gmail_fetch_mails"]),
        ],
    )


class TestMcpGetConfigClient(unittest.TestCase):
    def setUp(self):
        self.client, self.core = _with_mock_core(
            McpClient, "mcp_service", ProtoGetMcpConfigResponse(config=_proto_config())
        )

    def test_sends_config_id(self):
        response, _ = self.client.get_config("cfg_1")
        func, request = self.core.grpc_exec.call_args.args
        self.assertIs(func, self.client.mcp_service.GetMcpConfig.with_call)
        self.assertIsInstance(request, GetMcpConfigRequest)
        self.assertEqual(request.config_id, "cfg_1")
        self.assertEqual(response.config.name, "meeting-manager")

    def test_empty_config_id_raises_before_any_request(self):
        with self.assertRaisesRegex(ValueError, "config_id is required"):
            self.client.get_config("")
        self.core.grpc_exec.assert_not_called()

    def test_unknown_config_is_not_found_and_not_retried(self):
        client, rpc = _with_failing_rpc(
            McpClient,
            "mcp_service",
            "GetMcpConfig",
            _make_rpc_error(StatusCode.NOT_FOUND, message="config not found"),
        )
        with self.assertRaises(ScalekitNotFoundException):
            client.get_config("cfg_missing")
        self.assertEqual(rpc.call_count, 1)


class TestActionsMcpGetConfig(unittest.TestCase):
    def setUp(self):
        self.mcp_client = MagicMock()
        self.actions = ActionClient(
            MagicMock(), MagicMock(), mcp_client=self.mcp_client
        )

    def test_converts_the_response(self):
        self.mcp_client.get_config.return_value = (
            ProtoGetMcpConfigResponse(config=_proto_config()),
            MagicMock(),
        )
        result = self.actions.mcp.get_config("cfg_1")
        self.mcp_client.get_config.assert_called_once_with("cfg_1")
        self.assertIsInstance(result, GetMcpConfigResponse)
        config = result.config
        self.assertEqual(
            (
                config.id,
                config.name,
                config.description,
                config.mcp_server_url,
                config.tool_exposure,
            ),
            (
                "cfg_1",
                "meeting-manager",
                "Summarize mail",
                "https://example.com/mcp/cfg_1",
                "DIRECT",
            ),
        )
        mapping = config.connection_tool_mappings[0]
        self.assertEqual(
            (mapping.connection_name, mapping.tools), ("gmail", ["gmail_fetch_mails"])
        )
        self.assertIsNone(mapping.connected_account_id)
        self.assertEqual(result.to_dict()["config"]["name"], "meeting-manager")

    def test_response_without_config(self):
        self.mcp_client.get_config.return_value = (
            ProtoGetMcpConfigResponse(),
            MagicMock(),
        )
        self.assertIsNone(self.actions.mcp.get_config("cfg_1").config)

    def test_empty_config_id_raises_before_any_request(self):
        with self.assertRaisesRegex(ValueError, "config_id is required"):
            self.actions.mcp.get_config("")
        self.mcp_client.get_config.assert_not_called()

    def test_unknown_tool_exposure_is_kept_as_its_number(self):
        proto_config = _proto_config()
        proto_config.tool_exposure = 99
        self.mcp_client.get_config.return_value = (
            ProtoGetMcpConfigResponse(config=proto_config),
            MagicMock(),
        )
        config = self.actions.mcp.get_config("cfg_1").config
        self.assertEqual(config.tool_exposure, "99")
        self.assertEqual(config.name, "meeting-manager")

    def test_invalid_argument_propagates_as_bad_request(self):
        mcp_client, rpc = _with_failing_rpc(
            McpClient,
            "mcp_service",
            "GetMcpConfig",
            _make_rpc_error(StatusCode.INVALID_ARGUMENT, message="invalid config id"),
        )
        actions = ActionClient(MagicMock(), MagicMock(), mcp_client=mcp_client)
        with self.assertRaises(ScalekitBadRequestException):
            actions.mcp.get_config("not-a-config-id")
        self.assertEqual(rpc.call_count, 1)


class TestMcpConfigToolExposure(unittest.TestCase):
    """McpConfig never raises on a tool exposure mode newer than this SDK."""

    def _config(self, **fields):
        return ProtoMcpConfig(id="cfg_1", name="meeting-manager", **fields)

    def test_known_modes_keep_their_names(self):
        for mode, name in (
            (ToolExposure.DIRECT, "DIRECT"),
            (ToolExposure.META, "META"),
        ):
            with self.subTest(name=name):
                config = McpConfig.from_proto(self._config(tool_exposure=mode))
                self.assertEqual(config.tool_exposure, name)

    def test_unknown_mode_is_kept_as_its_number(self):
        config = McpConfig.from_proto(self._config(tool_exposure=99))
        self.assertEqual(config.tool_exposure, "99")

    def test_unset_and_unspecified_are_none(self):
        self.assertIsNone(McpConfig.from_proto(self._config()).tool_exposure)
        unspecified = self._config(tool_exposure=ToolExposure.TOOL_EXPOSURE_UNSPECIFIED)
        self.assertIsNone(McpConfig.from_proto(unspecified).tool_exposure)

    def test_list_and_create_responses_with_unknown_mode(self):
        listed = ListMcpConfigsResponse.from_proto(
            ProtoListMcpConfigsResponse(configs=[self._config(tool_exposure=99)])
        )
        self.assertEqual(listed.configs[0].tool_exposure, "99")
        created = CreateMcpConfigResponse.from_proto(
            ProtoCreateMcpConfigResponse(config=self._config(tool_exposure=99))
        )
        self.assertEqual(created.config.tool_exposure, "99")


class TestEnumName(unittest.TestCase):
    def test_known_unknown_and_unspecified(self):
        self.assertEqual(enum_name(ConnectorStatus, ConnectorStatus.ACTIVE), "ACTIVE")
        self.assertEqual(enum_name(ToolExposure, 99), "99")
        self.assertIsNone(enum_name(ToolExposure, 0))


if __name__ == "__main__":
    unittest.main()
