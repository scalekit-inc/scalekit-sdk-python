from typing import Optional

import grpc

from scalekit._convert import require
from scalekit.core import CoreClient
from scalekit.v1.users.users_pb2 import (
    CreateMembership,
    CreateMembershipRequest,
    CreateMembershipResponse,
    CreateUser,
    CreateUserAndMembershipRequest,
    CreateUserAndMembershipResponse,
    DeleteMembershipRequest,
    DeleteUserRequest,
    GetUserRequest,
    GetUserResponse,
    ListOrganizationUsersRequest,
    ListOrganizationUsersResponse,
    ListUserPermissionsRequest,
    ListUserPermissionsResponse,
    ListUserRolesRequest,
    ListUserRolesResponse,
    ListUsersRequest,
    ListUsersResponse,
    ResendInviteRequest,
    ResendInviteResponse,
    SearchOrganizationUsersRequest,
    SearchOrganizationUsersResponse,
    SearchUsersRequest,
    SearchUsersResponse,
    UpdateMembership,
    UpdateMembershipRequest,
    UpdateMembershipResponse,
    UpdateUser,
    UpdateUserRequest,
    UpdateUserResponse,
)
from scalekit.v1.users.users_pb2_grpc import UserServiceStub


class UserClient:
    """Class definition for User Client"""

    def __init__(self, core_client: CoreClient):
        """
        Initializer for User Client

        :param core_client    : CoreClient Object
        :type                 : ``` obj ```
        :returns
            None
        """
        self.core_client = core_client
        self.user_service = UserServiceStub(
            self.core_client.grpc_secure_channel
        )

    def create_user_and_membership(
        self, 
        organization_id: str, 
        user: CreateUser, 
        send_invitation_email: bool = True
    ) -> CreateUserAndMembershipResponse:
        """
        Method to create a new user and add them to an organization

        :param organization_id      : Organization id to create user for
        :type                       : ``` str ```
        :param user                : CreateUser object with expected values for user creation
        :type                       : ``` obj ```
        :param send_invitation_email: Whether to send invitation email to the user
        :type                       : ``` bool ```

        :returns:
            Create User And Membership Response
        """
        return self.core_client.grpc_exec(
            self.user_service.CreateUserAndMembership.with_call,
            CreateUserAndMembershipRequest(
                organization_id=organization_id,
                user=user,
                send_invitation_email=send_invitation_email
            ),
        )

    def get_user(self, user_id: str) -> GetUserResponse:
        """
        Method to get user by ID

        :param user_id         : User id to get user details
        :type                  : ``` str ```

        :returns:
            Get User Response
        """
        return self.core_client.grpc_exec(
            self.user_service.GetUser.with_call,
            GetUserRequest(id=user_id),
        )

    def get_user_by_external_id(self, external_id: str) -> GetUserResponse:
        """
        Method to get user by external ID

        :param external_id     : External id to get user details
        :type                  : ``` str ```

        :returns:
            Get User Response
        """
        return self.core_client.grpc_exec(
            self.user_service.GetUser.with_call,
            GetUserRequest(external_id=external_id),
        )

    def list_users(
        self,
        page_size: Optional[int] = None,
        page_token: Optional[str] = None
    ) -> ListUsersResponse:
        """
        Method to list all users in environment

        :param page_size       : Page size for pagination
        :type                  : ``` int ```
        :param page_token      : Page token for pagination
        :type                  : ``` str ```

        :returns:
            List Users Response
        """
        return self.core_client.grpc_exec(
            self.user_service.ListUsers.with_call,
            ListUsersRequest(
                page_size=page_size,
                page_token=page_token
            ),
        )

    def list_organization_users(
        self,
        organization_id: str,
        page_size: Optional[int] = None,
        page_token: Optional[str] = None
    ) -> ListOrganizationUsersResponse:
        """
        Method to list users for given organization id

        :param organization_id  : Organization id to list users for
        :type                   : ``` str ```
        :param page_size       : Page size for pagination
        :type                   : ``` int ```
        :param page_token      : Page token for pagination
        :type                   : ``` str ```

        :returns:
            List Organization Users Response
        """
        return self.core_client.grpc_exec(
            self.user_service.ListOrganizationUsers.with_call,
            ListOrganizationUsersRequest(
                organization_id=organization_id,
                page_size=page_size,
                page_token=page_token
            ),
        )

    def search_users(
        self,
        query: str,
        *,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> tuple[SearchUsersResponse, grpc.Call]:
        """Search the users of the environment.

        A ``query`` that is a whole user ID (``usr_...``) matches only that user.
        Any other ``query`` matches users whose external ID equals it exactly
        (case-sensitive) or whose email contains it (case-insensitive). No match
        returns an empty ``users`` list, not an error.

        Args:
            query: Text to search for, 3 to 100 characters (checked by the server).
            page_size: Users per page, at most 30. The server returns 10 when it
                is omitted.
            page_token: ``next_page_token`` (or ``prev_page_token``) of a previous
                response, to fetch that page.

        Returns:
            The ``(response, call)`` tuple, like the other methods of this client.
            ``response.users`` holds the matches, ``response.total_size`` the total
            number of matches, and ``response.next_page_token`` /
            ``response.prev_page_token`` the neighbouring pages (empty when there
            are none).

        Raises:
            ValueError: ``query`` is empty. Raised before any request is sent.
            ScalekitBadRequestException: ``query`` is shorter than 3 or longer than
                100 characters, ``page_size`` is above 30, or ``page_token`` is not
                a token the server returned.

        Example:
            response, _ = client.users.search_users("@example.com", page_size=20)
            for user in response.users:
                print(user.id, user.email)
            if response.next_page_token:
                response, _ = client.users.search_users(
                    "@example.com", page_size=20, page_token=response.next_page_token
                )
        """
        require("query", query)
        request = SearchUsersRequest(query=query)
        if page_size is not None:
            request.page_size = page_size
        if page_token is not None:
            request.page_token = page_token
        return self.core_client.grpc_exec(
            self.user_service.SearchUsers.with_call,
            request,
        )

    def search_organization_users(
        self,
        organization_id: str,
        query: str,
        *,
        page_size: int | None = None,
        page_token: str | None = None,
    ) -> tuple[SearchOrganizationUsersResponse, grpc.Call]:
        """Search the members of one organization.

        Matching is the same as :meth:`search_users` (a whole ``usr_...`` ID, an
        exact external ID, or part of an email), limited to members of
        ``organization_id``. An organization that does not exist is not an error:
        the response has an empty ``users`` list.

        Args:
            organization_id: ID of the organization whose members are searched,
                e.g. ``"org_123"``.
            query: Text to search for, 3 to 100 characters (checked by the server).
            page_size: Users per page, at most 30. The server returns 10 when it
                is omitted.
            page_token: ``next_page_token`` (or ``prev_page_token``) of a previous
                response, to fetch that page.

        Returns:
            The ``(response, call)`` tuple, like the other methods of this client.
            ``response`` has the same fields as for :meth:`search_users`: ``users``,
            ``total_size``, ``next_page_token`` and ``prev_page_token``.

        Raises:
            ValueError: ``organization_id`` or ``query`` is empty. Raised before any
                request is sent.
            ScalekitBadRequestException: ``organization_id`` is not a valid
                organization ID, ``query`` is shorter than 3 or longer than 100
                characters, ``page_size`` is above 30, or ``page_token`` is not a
                token the server returned.

        Example:
            response, _ = client.users.search_organization_users("org_123", "jane")
            for user in response.users:
                print(user.id, user.email)
        """
        require("organization_id", organization_id)
        require("query", query)
        request = SearchOrganizationUsersRequest(
            organization_id=organization_id,
            query=query,
        )
        if page_size is not None:
            request.page_size = page_size
        if page_token is not None:
            request.page_token = page_token
        return self.core_client.grpc_exec(
            self.user_service.SearchOrganizationUsers.with_call,
            request,
        )

    def update_user(self, user_id: str, user: UpdateUser) -> UpdateUserResponse:
        """
        Method to update an existing user by ID

        :param user_id         : User id to update
        :type                  : ``` str ```
        :param user            : UpdateUser object with expected values for user update
        :type                  : ``` obj ```

        :returns:
            Update User Response
        """
        return self.core_client.grpc_exec(
            self.user_service.UpdateUser.with_call,
            UpdateUserRequest(id=user_id, user=user),
        )

    def update_user_by_external_id(self, external_id: str, user: UpdateUser) -> UpdateUserResponse:
        """
        Method to update an existing user by external ID

        :param external_id     : External id to update
        :type                  : ``` str ```
        :param user            : UpdateUser object with expected values for user update
        :type                  : ``` obj ```

        :returns:
            Update User Response
        """
        return self.core_client.grpc_exec(
            self.user_service.UpdateUser.with_call,
            UpdateUserRequest(external_id=external_id, user=user),
        )

    def delete_user(self, user_id: str):
        """
        Method to delete user by ID

        :param user_id         : User id to be deleted
        :type                  : ``` str ```

        :returns:
            None
        """
        return self.core_client.grpc_exec(
            self.user_service.DeleteUser.with_call,
            DeleteUserRequest(id=user_id),
        )

    def delete_user_by_external_id(self, external_id: str):
        """
        Method to delete user by external ID

        :param external_id     : External id to be deleted
        :type                  : ``` str ```

        :returns:
            None
        """
        return self.core_client.grpc_exec(
            self.user_service.DeleteUser.with_call,
            DeleteUserRequest(external_id=external_id),
        )

    def create_membership(
        self,
        organization_id: str,
        user_id: str,
        membership: CreateMembership,
        send_invitation_email: bool = True
    ) -> CreateMembershipResponse:
        """
        Method to create a membership for a user by user ID

        :param organization_id  : Organization id
        :type                   : ``` str ```
        :param user_id          : User id
        :type                   : ``` str ```
        :param membership       : CreateMembership object
        :type                   : ``` obj ```
        :param send_invitation_email: Whether to send invitation email to the user
        :type                       : ``` bool ```

        :returns:
            Create Membership Response
        """
        return self.core_client.grpc_exec(
            self.user_service.CreateMembership.with_call,
            CreateMembershipRequest(
                organization_id=organization_id,
                id=user_id,
                membership=membership,
                send_invitation_email=send_invitation_email
            ),
        )

    def create_membership_by_external_id(
        self,
        organization_id: str,
        external_id: str,
        membership: CreateMembership,
        send_invitation_email: bool = True
    ) -> CreateMembershipResponse:
        """
        Method to create a membership for a user by external ID

        :param organization_id  : Organization id
        :type                   : ``` str ```
        :param external_id      : External id
        :type                   : ``` str ```
        :param membership       : CreateMembership object
        :type                   : ``` obj ```
        :param send_invitation_email: Whether to send invitation email to the user
        :type                       : ``` bool ```

        :returns:
            Create Membership Response
        """
        return self.core_client.grpc_exec(
            self.user_service.CreateMembership.with_call,
            CreateMembershipRequest(
                organization_id=organization_id,
                external_id=external_id,
                membership=membership,
                send_invitation_email=send_invitation_email
            ),
        )

    def update_membership(
        self,
        organization_id: str,
        user_id: str,
        membership: UpdateMembership
    ) -> UpdateMembershipResponse:
        """
        Method to update a membership for a user by user ID

        :param organization_id  : Organization id
        :type                   : ``` str ```
        :param user_id          : User id
        :type                   : ``` str ```
        :param membership       : UpdateMembership object
        :type                   : ``` obj ```

        :returns:
            Update Membership Response
        """
        return self.core_client.grpc_exec(
            self.user_service.UpdateMembership.with_call,
            UpdateMembershipRequest(
                organization_id=organization_id,
                id=user_id,
                membership=membership
            ),
        )

    def update_membership_by_external_id(
        self,
        organization_id: str,
        external_id: str,
        membership: UpdateMembership
    ) -> UpdateMembershipResponse:
        """
        Method to update a membership for a user by external ID

        :param organization_id  : Organization id
        :type                   : ``` str ```
        :param external_id      : External id
        :type                   : ``` str ```
        :param membership       : UpdateMembership object
        :type                   : ``` obj ```

        :returns:
            Update Membership Response
        """
        return self.core_client.grpc_exec(
            self.user_service.UpdateMembership.with_call,
            UpdateMembershipRequest(
                organization_id=organization_id,
                external_id=external_id,
                membership=membership
            ),
        )

    def delete_membership(
        self,
        organization_id: str,
        user_id: str
    ):
        """
        Method to delete a membership for a user by user ID

        :param organization_id  : Organization id
        :type                   : ``` str ```
        :param user_id          : User id
        :type                   : ``` str ```

        :returns:
            None
        """
        return self.core_client.grpc_exec(
            self.user_service.DeleteMembership.with_call,
            DeleteMembershipRequest(
                organization_id=organization_id,
                id=user_id
            ),
        )

    def delete_membership_by_external_id(
        self,
        organization_id: str,
        external_id: str
    ):
        """
        Method to delete a membership for a user by external ID

        :param organization_id  : Organization id
        :type                   : ``` str ```
        :param external_id      : External id
        :type                   : ``` str ```

        :returns:
            None
        """
        return self.core_client.grpc_exec(
            self.user_service.DeleteMembership.with_call,
            DeleteMembershipRequest(
                organization_id=organization_id,
                external_id=external_id
            ),
        )

    def resend_invite(
        self,
        organization_id: str,
        user_id: str
    ) -> ResendInviteResponse:
        """
        Method to resend an invitation email to a user who has a pending invitation

        :param organization_id  : Organization id containing the pending invitation
        :type                   : ``` str ```
        :param user_id          : User id who has a pending invitation
        :type                   : ``` str ```

        :returns:
            Resend Invite Response
        """
        return self.core_client.grpc_exec(
            self.user_service.ResendInvite.with_call,
            ResendInviteRequest(
                organization_id=organization_id,
                id=user_id
            ),
        )

    def list_user_roles(
        self,
        organization_id: str,
        user_id: str
    ) -> ListUserRolesResponse:
        """
        Method to list all roles assigned to a user in an organization

        :param organization_id  : Organization id containing the user
        :type                   : ``` str ```
        :param user_id          : User id to list roles for
        :type                   : ``` str ```

        :returns:
            List User Roles Response
        """
        return self.core_client.grpc_exec(
            self.user_service.ListUserRoles.with_call,
            ListUserRolesRequest(
                organization_id=organization_id,
                user_id=user_id
            ),
        )

    def list_user_permissions(
        self,
        organization_id: str,
        user_id: str
    ) -> ListUserPermissionsResponse:
        """
        Method to list all permissions granted to a user in an organization

        :param organization_id  : Organization id containing the user
        :type                   : ``` str ```
        :param user_id          : User id to list permissions for
        :type                   : ``` str ```

        :returns:
            List User Permissions Response
        """
        return self.core_client.grpc_exec(
            self.user_service.ListUserPermissions.with_call,
            ListUserPermissionsRequest(
                organization_id=organization_id,
                user_id=user_id
            ),
        )


