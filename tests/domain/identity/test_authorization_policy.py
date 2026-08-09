import uuid

import pytest

from domain.identity.account import UserRole
from domain.identity.authorization import (
    AccountAdministrationDenied,
    AccountAdministrationPolicy,
    AccountAdministrationRequiresActor,
    Permission,
    RoleAssignmentContext,
    RoleAssignmentDenied,
    RoleAssignmentPolicy,
    RoleAssignmentRequiresActor,
    RoleCannotBeSelfAssigned,
    permissions_for_role,
)


def _context(**overrides):
    values = {
        "target_user_id": uuid.uuid4(),
        "current_role": UserRole.PLANNER,
        "new_role": UserRole.VENDOR,
        "actor_user_id": uuid.uuid4(),
        "actor_role": UserRole.ADMIN,
        "permissions": None,
    }
    values.update(overrides)
    return RoleAssignmentContext.for_actor(**values)


def test_admin_role_grants_role_assignment_permissions():
    assert Permission.ASSIGN_USER_ROLE in permissions_for_role(UserRole.ADMIN)
    assert Permission.ASSIGN_ADMIN_ROLE in permissions_for_role(UserRole.ADMIN)
    assert permissions_for_role(UserRole.PLANNER) == frozenset()


def test_policy_allows_admin_to_assign_non_admin_role():
    RoleAssignmentPolicy().ensure_can_assign(_context())


def test_policy_requires_actor_for_role_transition():
    with pytest.raises(RoleAssignmentRequiresActor):
        RoleAssignmentPolicy().ensure_can_assign(
            _context(actor_user_id=None, actor_role=None)
        )


def test_policy_denies_self_assignment_to_admin():
    user_id = uuid.uuid4()
    with pytest.raises(RoleCannotBeSelfAssigned):
        RoleAssignmentPolicy().ensure_can_assign(
            _context(
                target_user_id=user_id,
                new_role=UserRole.ADMIN,
                actor_user_id=user_id,
                actor_role=UserRole.ADMIN,
            )
        )


def test_policy_requires_admin_assignment_permission_for_escalation():
    with pytest.raises(RoleAssignmentDenied):
        RoleAssignmentPolicy().ensure_can_assign(
            _context(
                new_role=UserRole.ADMIN,
                permissions={Permission.ASSIGN_USER_ROLE},
            )
        )


class _AdministerTarget:
    """Minimal target-shaped stub: the policy only needs the object's existence."""

    def __init__(self):
        self.id = uuid.uuid4()


class _Actor:
    def __init__(self, role):
        self.id = uuid.uuid4()
        self.role = role


def test_administer_account_permission_granted_only_to_admin():
    assert Permission.ADMINISTER_ACCOUNT in permissions_for_role(UserRole.ADMIN)
    assert Permission.ADMINISTER_ACCOUNT not in permissions_for_role(UserRole.PLANNER)
    assert Permission.ADMINISTER_ACCOUNT not in permissions_for_role(UserRole.VENDOR)


def test_account_administration_policy_allows_admin():
    policy = AccountAdministrationPolicy()
    assert policy.can_administer_account(_Actor(UserRole.ADMIN), _AdministerTarget())
    policy.ensure_can_administer(_Actor(UserRole.ADMIN), _AdministerTarget())


def test_account_administration_policy_denies_non_admin_roles():
    policy = AccountAdministrationPolicy()
    target = _AdministerTarget()
    for role in (UserRole.PLANNER, UserRole.VENDOR):
        assert policy.can_administer_account(_Actor(role), target) is False
        with pytest.raises(AccountAdministrationDenied):
            policy.ensure_can_administer(_Actor(role), target)


def test_account_administration_policy_requires_actor():
    policy = AccountAdministrationPolicy()
    assert policy.can_administer_account(None, _AdministerTarget()) is False
    with pytest.raises(AccountAdministrationRequiresActor):
        policy.ensure_can_administer(None, _AdministerTarget())
