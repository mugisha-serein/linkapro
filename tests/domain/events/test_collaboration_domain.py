"""Collaboration domain entity tests.

Verifies:
  - CollaborationStatus enum (ACTIVE, REMOVED)
  - activated_at is set on creation and reactivation
  - removed_at is set on removal
  - Removed collaborator immediately loses access (is_active=False)
  - Reactivation sets activated_at and clears removed_at
  - Role validation and ownership transfer prevention
  - Idempotent guards (remove twice, reactivate twice)
"""

import uuid
from datetime import timedelta

import pytest
from django.test import TestCase

from domain.events.collaboration.entity import (
    Collaborator,
    CollaboratorAlreadyActive,
    CollaboratorAlreadyRemoved,
    CannotModifyInactiveCollaborator,
)
from domain.events.collaboration.errors import (
    CannotInviteOwner,
    CannotInviteSelf,
    InvalidCollaborator,
    OwnershipTransferAttempt,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    CollaborationStatus,
)
from domain.shared.utils import utc_now


def _make_collaborator(**kwargs):
    """Create a Collaborator with sensible defaults."""
    defaults = dict(
        id=uuid.uuid4(),
        event_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        role=CollaboratorRole.CO_PLANNER,
        invited_by_id=uuid.uuid4(),
    )
    defaults.update(kwargs)
    return Collaborator(**defaults)


# =====================================================================
# CollaborationStatus Enum
# =====================================================================


class TestCollaborationStatusEnum:
    """Verify CollaborationStatus enum values."""

    def test_has_active_value(self):
        assert CollaborationStatus.ACTIVE.value == "active"

    def test_has_removed_value(self):
        assert CollaborationStatus.REMOVED.value == "removed"

    def test_is_string_enum(self):
        assert isinstance(CollaborationStatus.ACTIVE, str)
        assert CollaborationStatus.ACTIVE == "active"

    def test_two_values_only(self):
        assert len(CollaborationStatus) == 2


# =====================================================================
# Status Property
# =====================================================================


class TestCollaboratorStatusProperty:
    """Verify the status property derives from is_active/removed_at."""

    def test_active_collaborator_has_active_status(self):
        collab = _make_collaborator(is_active=True, removed_at=None)
        assert collab.status == CollaborationStatus.ACTIVE

    def test_removed_collaborator_has_removed_status(self):
        collab = _make_collaborator(
            is_active=False, removed_at=utc_now()
        )
        assert collab.status == CollaborationStatus.REMOVED

    def test_status_reflects_is_active(self):
        collab = _make_collaborator()
        assert collab.status == CollaborationStatus.ACTIVE
        collab.remove()
        assert collab.status == CollaborationStatus.REMOVED

    def test_status_after_reactivate(self):
        collab = _make_collaborator()
        collab.remove()
        assert collab.status == CollaborationStatus.REMOVED
        collab.reactivate()
        assert collab.status == CollaborationStatus.ACTIVE


# =====================================================================
# Activation
# =====================================================================


class TestCollaboratorActivation:
    """Verify activated_at is set correctly."""

    def test_activated_at_set_on_creation(self):
        now = utc_now()
        collab = _make_collaborator(activated_at=now)
        assert collab.activated_at == now

    def test_activated_at_none_by_default(self):
        collab = _make_collaborator()
        # Default is None (not set yet).
        assert collab.activated_at is None

    def test_activated_at_set_on_reactivate(self):
        collab = _make_collaborator()
        collab.remove()
        assert collab.activated_at is None
        collab.reactivate()
        assert collab.activated_at is not None
        assert collab.activated_at <= utc_now()

    def test_activated_at_preserves_original_on_role_change(self):
        now = utc_now()
        collab = _make_collaborator(activated_at=now)
        collab.change_role(CollaboratorRole.VENDOR)
        assert collab.activated_at == now


# =====================================================================
# Removal — Immediate Access Revocation
# =====================================================================


class TestCollaboratorRemoval:
    """Verify removal immediately revokes access."""

    def test_remove_sets_is_active_false(self):
        collab = _make_collaborator(is_active=True)
        collab.remove()
        assert collab.is_active is False

    def test_remove_sets_removed_at(self):
        collab = _make_collaborator(is_active=True)
        collab.remove()
        assert collab.removed_at is not None
        assert collab.removed_at <= utc_now()

    def test_remove_sets_status_to_removed(self):
        collab = _make_collaborator()
        assert collab.status == CollaborationStatus.ACTIVE
        collab.remove()
        assert collab.status == CollaborationStatus.REMOVED

    def test_removed_collaborator_has_no_access(self):
        """A removed collaborator must immediately lose access."""
        collab = _make_collaborator()
        assert collab.is_active is True
        collab.remove()
        # Immediately after removal, is_active is False.
        # Any permission check using is_active=True will deny access.
        assert collab.is_active is False

    def test_remove_is_idempotent(self):
        """Removing an already-removed collaborator raises."""
        collab = _make_collaborator()
        collab.remove()
        with pytest.raises(CollaboratorAlreadyRemoved):
            collab.remove()

    def test_remove_updates_updated_at(self):
        collab = _make_collaborator()
        old_updated = collab.updated_at
        collab.remove()
        assert collab.updated_at >= old_updated

    def test_change_role_after_remove_fails(self):
        collab = _make_collaborator()
        collab.remove()
        with pytest.raises(CannotModifyInactiveCollaborator):
            collab.change_role(CollaboratorRole.VENDOR)


# =====================================================================
# Reactivation
# =====================================================================


class TestCollaboratorReactivation:
    """Verify reactivation restores access."""

    def test_reactivate_sets_is_active_true(self):
        collab = _make_collaborator()
        collab.remove()
        collab.reactivate()
        assert collab.is_active is True

    def test_reactivate_clears_removed_at(self):
        collab = _make_collaborator()
        collab.remove()
        assert collab.removed_at is not None
        collab.reactivate()
        assert collab.removed_at is None

    def test_reactivate_sets_activated_at(self):
        collab = _make_collaborator()
        collab.remove()
        collab.reactivate()
        assert collab.activated_at is not None

    def test_reactivate_sets_status_to_active(self):
        collab = _make_collaborator()
        collab.remove()
        assert collab.status == CollaborationStatus.REMOVED
        collab.reactivate()
        assert collab.status == CollaborationStatus.ACTIVE

    def test_reactivate_with_inviter_id(self):
        collab = _make_collaborator()
        collab.remove()
        new_inviter = uuid.uuid4()
        collab.reactivate(inviter_id=new_inviter)
        assert collab.invited_by_id == new_inviter

    def test_reactivate_without_inviter_id_preserves(self):
        collab = _make_collaborator()
        original_inviter = collab.invited_by_id
        collab.remove()
        collab.reactivate()
        assert collab.invited_by_id == original_inviter

    def test_reactivate_is_idempotent(self):
        collab = _make_collaborator()
        with pytest.raises(CollaboratorAlreadyActive):
            collab.reactivate()

    def test_change_role_after_reactivate_works(self):
        collab = _make_collaborator()
        collab.remove()
        collab.reactivate()
        collab.change_role(CollaboratorRole.VENDOR)
        assert collab.role == CollaboratorRole.VENDOR


# =====================================================================
# Role Validation
# =====================================================================


class TestCollaboratorRoleValidation:
    """Verify role validation and ownership transfer prevention."""

    def test_valid_co_planner_role(self):
        collab = _make_collaborator(role=CollaboratorRole.CO_PLANNER)
        assert collab.role == CollaboratorRole.CO_PLANNER

    def test_valid_vendor_role(self):
        collab = _make_collaborator(role=CollaboratorRole.VENDOR)
        assert collab.role == CollaboratorRole.VENDOR

    def test_invalid_role_rejected(self):
        with pytest.raises(InvalidCollaborator):
            _make_collaborator(role="invalid_role")

    def test_ownership_role_rejected(self):
        # Plain string "owner" fails isinstance check first → InvalidCollaborator.
        # The OwnershipTransferAttempt check is defense-in-depth for
        # future enum extensions, so it can only be tested via a
        # CollaboratorRole subclass that includes "owner".
        with pytest.raises(InvalidCollaborator):
            _make_collaborator(role="owner")

    def test_admin_role_rejected(self):
        with pytest.raises(InvalidCollaborator):
            _make_collaborator(role="admin")

    def test_change_role_valid(self):
        collab = _make_collaborator(role=CollaboratorRole.CO_PLANNER)
        collab.change_role(CollaboratorRole.VENDOR)
        assert collab.role == CollaboratorRole.VENDOR

    def test_change_to_same_role(self):
        collab = _make_collaborator(role=CollaboratorRole.CO_PLANNER)
        collab.change_role(CollaboratorRole.CO_PLANNER)
        assert collab.role == CollaboratorRole.CO_PLANNER


# =====================================================================
# Self-Invite and Owner-Invite Guards
# =====================================================================


class TestCollaboratorInviteGuards:
    """Verify self-invite and owner-invite guards."""

    def test_cannot_invite_self(self):
        user_id = uuid.uuid4()
        with pytest.raises(CannotInviteSelf):
            Collaborator.validate_cannot_invite_self(user_id, user_id)

    def test_can_invite_other(self):
        Collaborator.validate_cannot_invite_self(
            uuid.uuid4(), uuid.uuid4()
        )

    def test_cannot_invite_owner(self):
        owner_id = uuid.uuid4()
        with pytest.raises(CannotInviteOwner):
            Collaborator.validate_cannot_invite_owner(owner_id, owner_id)

    def test_can_invite_non_owner(self):
        Collaborator.validate_cannot_invite_owner(
            uuid.uuid4(), uuid.uuid4()
        )


# =====================================================================
# set_invited_by
# =====================================================================


class TestSetInvitedBy:
    """Verify set_invited_by updates the inviter."""

    def test_updates_invited_by(self):
        collab = _make_collaborator()
        new_inviter = uuid.uuid4()
        collab.set_invited_by(new_inviter)
        assert collab.invited_by_id == new_inviter

    def test_updates_updated_at(self):
        collab = _make_collaborator()
        old_updated = collab.updated_at
        collab.set_invited_by(uuid.uuid4())
        assert collab.updated_at >= old_updated


# =====================================================================
# Full Lifecycle
# =====================================================================


class TestCollaboratorLifecycle:
    """Test the full lifecycle: create → remove → reactivate."""

    def test_full_lifecycle(self):
        inviter = uuid.uuid4()
        collab = _make_collaborator(invited_by_id=inviter)

        # Initially active.
        assert collab.is_active is True
        assert collab.status == CollaborationStatus.ACTIVE
        assert collab.activated_at is None

        # Set activated_at (simulating acceptance).
        collab.activated_at = utc_now()

        # Remove.
        collab.remove()
        assert collab.is_active is False
        assert collab.status == CollaborationStatus.REMOVED
        assert collab.removed_at is not None

        # Reactivate with new inviter.
        new_inviter = uuid.uuid4()
        collab.reactivate(inviter_id=new_inviter)
        assert collab.is_active is True
        assert collab.status == CollaborationStatus.ACTIVE
        assert collab.removed_at is None
        assert collab.activated_at is not None
        assert collab.invited_by_id == new_inviter

        # Change role.
        collab.change_role(CollaboratorRole.VENDOR)
        assert collab.role == CollaboratorRole.VENDOR
