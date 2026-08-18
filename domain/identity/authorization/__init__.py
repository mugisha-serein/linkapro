"""Identity authorization domain model."""

from .account_administration_policy import AccountAdministrationPolicy
from .authorization_errors import (
    AccountAdministrationDenied,
    AccountAdministrationRequiresActor,
    AuthorizationError,
    RoleAssignmentDenied,
    RoleAssignmentRequiresActor,
    RoleCannotBeSelfAssigned,
)
from .authorization_events import UserRoleChanged
from .permission import Permission
from .resource import (
    InvalidResourceError,
    Resource,
    ResourcePermission,
    permission_covers,
)
from .role_assignment_policy import RoleAssignmentContext, RoleAssignmentPolicy
from .role_permissions import ROLE_PERMISSIONS, permissions_for_role

__all__ = [
    "ROLE_PERMISSIONS",
    "AccountAdministrationDenied",
    "AccountAdministrationPolicy",
    "AccountAdministrationRequiresActor",
    "AuthorizationError",
    "InvalidResourceError",
    "Permission",
    "Resource",
    "ResourcePermission",
    "RoleAssignmentContext",
    "RoleAssignmentDenied",
    "RoleAssignmentPolicy",
    "RoleAssignmentRequiresActor",
    "RoleCannotBeSelfAssigned",
    "UserRoleChanged",
    "permission_covers",
    "permissions_for_role",
]
