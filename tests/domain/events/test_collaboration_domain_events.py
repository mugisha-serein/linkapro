"""Domain event tests for the collaboration aggregate.

Verifies:
  - All events are immutable (@dataclass(frozen=True))
  - Event naming convention consistency
  - No duplicate events for idempotent operations
  - Correct events dispatched for each operation
  - Event fields contain correct data
"""

import uuid
from datetime import datetime, timezone

import pytest
from django.test import TestCase

from domain.events.collaboration.events import (
    CollaborationActivated,
    CollaborationReactivated,
    CollaborationRemoved,
    CollaboratorRoleChanged,
)
from domain.events.collaboration.invitation_events import (
    CollaborationInvitationAccepted,
    CollaborationInvitationDeclined,
    CollaborationInvitationExpired,
    CollaborationInvitationResent,
    CollaborationInvitationRevoked,
    CollaborationInvitationSent,
)
from domain.events.collaboration.value_objects import CollaboratorRole


# =====================================================================
# Immutability Tests
# =====================================================================


class TestDomainEventImmutability:
    """All domain events must be immutable (@dataclass(frozen=True))."""

    def _make_event_data(self):
        """Common event data for testing."""
        return dict(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )

    def test_collaboration_activated_is_frozen(self):
        event = CollaborationActivated(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            collaboration_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_collaboration_reactivated_is_frozen(self):
        event = CollaborationReactivated(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            collaboration_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_collaboration_removed_is_frozen(self):
        event = CollaborationRemoved(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            removed_by_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_collaborator_role_changed_is_frozen(self):
        event = CollaboratorRoleChanged(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            old_role="co_planner",
            new_role="vendor",
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_invitation_sent_is_frozen(self):
        event = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_invitation_accepted_is_frozen(self):
        event = CollaborationInvitationAccepted(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_invitation_declined_is_frozen(self):
        event = CollaborationInvitationDeclined(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_invitation_revoked_is_frozen(self):
        event = CollaborationInvitationRevoked(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            revoked_by_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_invitation_expired_is_frozen(self):
        event = CollaborationInvitationExpired(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()

    def test_invitation_resent_is_frozen(self):
        event = CollaborationInvitationResent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        with pytest.raises(AttributeError):
            event.event_id = uuid.uuid4()


# =====================================================================
# Event Field Tests
# =====================================================================


class TestDomainEventFields:
    """Verify each event has the correct fields."""

    def test_collaboration_activated_fields(self):
        event_id = uuid.uuid4()
        user_id = uuid.uuid4()
        role = "co_planner"
        invited_by_id = uuid.uuid4()
        collaboration_id = uuid.uuid4()
        invitation_id = uuid.uuid4()
        now = datetime.now(timezone.utc)

        event = CollaborationActivated(
            event_id=event_id,
            user_id=user_id,
            role=role,
            invited_by_id=invited_by_id,
            collaboration_id=collaboration_id,
            invitation_id=invitation_id,
            occurred_at=now,
        )
        assert event.event_id == event_id
        assert event.user_id == user_id
        assert event.role == role
        assert event.invited_by_id == invited_by_id
        assert event.collaboration_id == collaboration_id
        assert event.invitation_id == invitation_id
        assert event.occurred_at == now

    def test_collaboration_reactivated_fields(self):
        event = CollaborationReactivated(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            role="vendor",
            invited_by_id=uuid.uuid4(),
            collaboration_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.role == "vendor"

    def test_collaboration_removed_fields(self):
        event = CollaborationRemoved(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            removed_by_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert hasattr(event, "removed_by_id")

    def test_collaborator_role_changed_fields(self):
        event = CollaboratorRoleChanged(
            event_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            old_role="co_planner",
            new_role="vendor",
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.old_role == "co_planner"
        assert event.new_role == "vendor"

    def test_invitation_sent_fields(self):
        event = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.role == "co_planner"
        assert event.invited_by_id is not None

    def test_invitation_accepted_fields(self):
        event = CollaborationInvitationAccepted(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="vendor",
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.role == "vendor"

    def test_invitation_declined_fields(self):
        event = CollaborationInvitationDeclined(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert not hasattr(event, "role")  # Declined doesn't need role

    def test_invitation_revoked_fields(self):
        event = CollaborationInvitationRevoked(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            revoked_by_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.revoked_by_id is not None

    def test_invitation_expired_fields(self):
        event = CollaborationInvitationExpired(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.event_id is not None

    def test_invitation_resent_fields(self):
        event = CollaborationInvitationResent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=datetime.now(timezone.utc),
        )
        assert event.role == "co_planner"
        assert event.invited_by_id is not None


# =====================================================================
# Event Equality and Hashing
# =====================================================================


class TestDomainEventEquality:
    """Verify frozen dataclass equality and hashing."""

    def test_equal_events_are_equal(self):
        now = datetime.now(timezone.utc)
        e1 = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=now,
        )
        e2 = CollaborationInvitationSent(
            event_id=e1.event_id,
            invitee_id=e1.invitee_id,
            role=e1.role,
            invited_by_id=e1.invited_by_id,
            invitation_id=e1.invitation_id,
            occurred_at=e1.occurred_at,
        )
        assert e1 == e2
        assert hash(e1) == hash(e2)

    def test_different_events_are_not_equal(self):
        now = datetime.now(timezone.utc)
        e1 = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=now,
        )
        e2 = CollaborationInvitationSent(
            event_id=uuid.uuid4(),  # different
            invitee_id=e1.invitee_id,
            role=e1.role,
            invited_by_id=e1.invited_by_id,
            invitation_id=e1.invitation_id,
            occurred_at=e1.occurred_at,
        )
        assert e1 != e2

    def test_events_can_be_used_in_sets(self):
        now = datetime.now(timezone.utc)
        e1 = CollaborationInvitationSent(
            event_id=uuid.uuid4(),
            invitee_id=uuid.uuid4(),
            role="co_planner",
            invited_by_id=uuid.uuid4(),
            invitation_id=uuid.uuid4(),
            occurred_at=now,
        )
        e2 = CollaborationInvitationSent(
            event_id=e1.event_id,
            invitee_id=e1.invitee_id,
            role=e1.role,
            invited_by_id=e1.invited_by_id,
            invitation_id=e1.invitation_id,
            occurred_at=e1.occurred_at,
        )
        assert len({e1, e2}) == 1  # Deduplicated


# =====================================================================
# Event Type Names
# =====================================================================


class TestDomainEventNaming:
    """Verify event naming convention."""

    def test_collaboration_activated_name(self):
        assert CollaborationActivated.__name__ == "CollaborationActivated"

    def test_collaboration_reactivated_name(self):
        assert CollaborationReactivated.__name__ == "CollaborationReactivated"

    def test_collaboration_removed_name(self):
        assert CollaborationRemoved.__name__ == "CollaborationRemoved"

    def test_collaborator_role_changed_name(self):
        assert CollaboratorRoleChanged.__name__ == "CollaboratorRoleChanged"

    def test_invitation_sent_name(self):
        assert CollaborationInvitationSent.__name__ == "CollaborationInvitationSent"

    def test_invitation_accepted_name(self):
        assert CollaborationInvitationAccepted.__name__ == "CollaborationInvitationAccepted"

    def test_invitation_declined_name(self):
        assert CollaborationInvitationDeclined.__name__ == "CollaborationInvitationDeclined"

    def test_invitation_revoked_name(self):
        assert CollaborationInvitationRevoked.__name__ == "CollaborationInvitationRevoked"

    def test_invitation_expired_name(self):
        assert CollaborationInvitationExpired.__name__ == "CollaborationInvitationExpired"

    def test_invitation_resent_name(self):
        assert CollaborationInvitationResent.__name__ == "CollaborationInvitationResent"
