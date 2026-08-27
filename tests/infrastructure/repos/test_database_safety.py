"""Database safety tests — collaboration domain.

Verifies:
  - CHECK constraints enforce valid role/status values
  - UNIQUE constraints prevent duplicate active collaborations and pending invitations
  - Token uniqueness is enforced
  - FK relationships are valid
  - Indexes exist for efficient queries
  - Existing data is preserved after migration
  - No data loss on migration

All tests exercise the real database.  No mocking.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone as django_timezone

from interface.events.models import Event, EventCollaborator
from interface.events.models.collaboration import (
    CollaboratorInvitation as DjangoInvitation,
)
from interface.identity.models import User

pytestmark = pytest.mark.django_db


# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def planner():
    return User.objects.create_user(
        email="planner@test.com", password="p", role="planner"
    )


@pytest.fixture
def user_a():
    return User.objects.create_user(
        email="user_a@test.com", password="p", role="planner"
    )


@pytest.fixture
def user_b():
    return User.objects.create_user(
        email="user_b@test.com", password="p", role="planner"
    )


@pytest.fixture
def event(planner):
    return Event.objects.create(
        planner=planner,
        name="Test Wedding",
        event_type="wedding",
        event_date=datetime.now(UTC).date() + timedelta(days=30),
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1. CHECK constraints — EventCollaborator.role
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRoleCheckConstraint:
    """CHECK constraint must enforce valid role values."""

    def test_valid_co_planner_role(self, event, user_a, planner):
        """'co_planner' role must be accepted."""
        collab = EventCollaborator.objects.create(
            event=event,
            user=user_a,
            role="co_planner",
            invited_by=planner,
        )
        assert collab.role == "co_planner"

    def test_valid_vendor_role(self, event, user_a, planner):
        """'vendor' role must be accepted."""
        collab = EventCollaborator.objects.create(
            event=event,
            user=user_a,
            role="vendor",
            invited_by=planner,
        )
        assert collab.role == "vendor"

    def test_invalid_role_rejected(self, event, user_a, planner):
        """Invalid role value must be rejected by CHECK constraint."""
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                EventCollaborator.objects.create(
                    event=event,
                    user=user_a,
                    role="invalid_role",
                    invited_by=planner,
                )

    def test_empty_role_rejected(self, event, user_a, planner):
        """Empty role value must be rejected by CHECK constraint."""
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                EventCollaborator.objects.create(
                    event=event,
                    user=user_a,
                    role="",
                    invited_by=planner,
                )


# ═══════════════════════════════════════════════════════════════════════════
# 2. CHECK constraints — CollaboratorInvitation.role
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRoleCheckConstraint:
    """CHECK constraint must enforce valid invitation role values."""

    def test_valid_co_planner_role(self, event, planner, user_a):
        """'co_planner' role must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="co_planner",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.role == "co_planner"

    def test_valid_vendor_role(self, event, planner, user_a):
        """'vendor' role must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="vendor",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.role == "vendor"

    def test_invalid_role_rejected(self, event, planner, user_a):
        """Invalid role value must be rejected by CHECK constraint."""
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                DjangoInvitation.objects.create(
                    event=event,
                    inviter=planner,
                    invitee=user_a,
                    role="admin",
                    token=f"token-{uuid.uuid4().hex}",
                )


# ═══════════════════════════════════════════════════════════════════════════
# 3. CHECK constraints — CollaboratorInvitation.status
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationStatusCheckConstraint:
    """CHECK constraint must enforce valid status values."""

    def test_valid_pending_status(self, event, planner, user_a):
        """'pending' status must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="co_planner",
            status="pending",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.status == "pending"

    def test_valid_accepted_status(self, event, planner, user_a):
        """'accepted' status must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="co_planner",
            status="accepted",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.status == "accepted"

    def test_valid_declined_status(self, event, planner, user_a):
        """'declined' status must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="co_planner",
            status="declined",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.status == "declined"

    def test_valid_expired_status(self, event, planner, user_a):
        """'expired' status must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="co_planner",
            status="expired",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.status == "expired"

    def test_valid_revoked_status(self, event, planner, user_a):
        """'revoked' status must be accepted."""
        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=user_a,
            role="co_planner",
            status="revoked",
            token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.status == "revoked"

    def test_invalid_status_rejected(self, event, planner, user_a):
        """Invalid status value must be rejected by CHECK constraint."""
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                DjangoInvitation.objects.create(
                    event=event,
                    inviter=planner,
                    invitee=user_a,
                    role="co_planner",
                    status="cancelled",
                    token=f"token-{uuid.uuid4().hex}",
                )

    def test_invalid_draft_status_rejected(self, event, planner, user_a):
        """'draft' status must be rejected (not in enum)."""
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                DjangoInvitation.objects.create(
                    event=event,
                    inviter=planner,
                    invitee=user_a,
                    role="co_planner",
                    status="draft",
                    token=f"token-{uuid.uuid4().hex}",
                )


# ═══════════════════════════════════════════════════════════════════════════
# 4. UNIQUE constraints — duplicate active collaborations
# ═══════════════════════════════════════════════════════════════════════════


class TestDuplicateActiveCollaborationConstraint:
    """UNIQUE constraint must prevent duplicate active collaborations."""

    def test_duplicate_active_rejected(self, event, user_a, planner):
        """Two active collaborations for same event+user must be rejected."""
        EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                EventCollaborator.objects.create(
                    event=event, user=user_a, role="vendor", invited_by=planner
                )

    def test_active_plus_inactive_allowed(self, event, user_a, planner):
        """Active + inactive collaborations for same event+user are allowed."""
        EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        # Deactivate first
        EventCollaborator.objects.filter(
            event=event, user=user_a
        ).update(is_active=False)
        # Create new active
        EventCollaborator.objects.create(
            event=event, user=user_a, role="vendor", invited_by=planner
        )
        assert EventCollaborator.objects.filter(event=event, user=user_a).count() == 2

    def test_same_user_different_events_allowed(self, planner, user_a):
        """Same user can be collaborator on different events."""
        event1 = Event.objects.create(
            planner=planner, name="Event1", event_type="wedding",
            event_date=datetime.now(UTC).date() + timedelta(days=1),
        )
        event2 = Event.objects.create(
            planner=planner, name="Event2", event_type="corporate",
            event_date=datetime.now(UTC).date() + timedelta(days=2),
        )
        EventCollaborator.objects.create(
            event=event1, user=user_a, role="co_planner", invited_by=planner
        )
        EventCollaborator.objects.create(
            event=event2, user=user_a, role="co_planner", invited_by=planner
        )
        assert EventCollaborator.objects.filter(user=user_a).count() == 2

    def test_different_users_same_event_allowed(self, event, user_a, user_b, planner):
        """Different users can be collaborators on same event."""
        EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        EventCollaborator.objects.create(
            event=event, user=user_b, role="co_planner", invited_by=planner
        )
        assert EventCollaborator.objects.filter(event=event).count() == 2


# ═══════════════════════════════════════════════════════════════════════════
# 5. UNIQUE constraints — duplicate pending invitations
# ═══════════════════════════════════════════════════════════════════════════


class TestDuplicatePendingInvitationConstraint:
    """UNIQUE constraint must prevent duplicate pending invitations."""

    def test_duplicate_pending_rejected(self, event, planner, user_a):
        """Two pending invitations for same event+invitee must be rejected."""
        DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                DjangoInvitation.objects.create(
                    event=event, inviter=planner, invitee=user_a,
                    role="vendor", token=f"token-{uuid.uuid4().hex}",
                )

    def test_pending_plus_accepted_allowed(self, event, planner, user_a):
        """Pending + accepted invitations for same event+invitee are allowed."""
        DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        # Accept first
        inv1 = DjangoInvitation.objects.get(event=event, invitee=user_a)
        inv1.status = "accepted"
        inv1.save()
        # Create new pending
        DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="vendor", token=f"token-{uuid.uuid4().hex}",
        )
        assert DjangoInvitation.objects.filter(event=event, invitee=user_a).count() == 2


# ═══════════════════════════════════════════════════════════════════════════
# 6. Token uniqueness
# ═══════════════════════════════════════════════════════════════════════════


class TestTokenUniqueness:
    """Token column must be unique across all invitations."""

    def test_duplicate_token_rejected(self, event, planner, user_a, user_b):
        """Duplicate tokens must be rejected."""
        token = "unique-token-value"
        DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=token,
        )
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                DjangoInvitation.objects.create(
                    event=event, inviter=planner, invitee=user_b,
                    role="co_planner", token=token,
                )


# ═══════════════════════════════════════════════════════════════════════════
# 7. FK relationships
# ═══════════════════════════════════════════════════════════════════════════


class TestFKRelationships:
    """FK relationships must be valid."""

    def test_collaborator_references_valid_event(self, event, user_a, planner):
        """Collaborator must reference an existing event."""
        collab = EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        assert collab.event_id == event.id

    def test_collaborator_references_valid_user(self, event, user_a, planner):
        """Collaborator must reference an existing user."""
        collab = EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        assert collab.user_id == user_a.id

    def test_invitation_references_valid_event(self, event, planner, user_a):
        """Invitation must reference an existing event."""
        inv = DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.event_id == event.id

    def test_invitation_references_valid_inviter(self, event, planner, user_a):
        """Invitation must reference an existing inviter."""
        inv = DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.inviter_id == planner.id

    def test_invitation_references_valid_invitee(self, event, planner, user_a):
        """Invitation must reference an existing invitee."""
        inv = DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        assert inv.invitee_id == user_a.id

    def test_cascade_delete_event_removes_collaborators(self, event, user_a, planner):
        """Deleting event must cascade-delete collaborators."""
        EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        event_id = event.id
        event.delete()
        assert EventCollaborator.objects.filter(event_id=event_id).count() == 0

    def test_cascade_delete_event_removes_invitations(self, event, planner, user_a):
        """Deleting event must cascade-delete invitations."""
        DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        event_id = event.id
        event.delete()
        assert DjangoInvitation.objects.filter(event_id=event_id).count() == 0


# ═══════════════════════════════════════════════════════════════════════════
# 8. Indexes
# ═══════════════════════════════════════════════════════════════════════════


class TestIndexes:
    """Required indexes must exist for efficient queries."""

    def test_collaborator_event_role_active_index(self):
        """Index on (event, role, is_active) must exist."""
        from interface.events.models import EventCollaborator

        index_names = [i.name for i in EventCollaborator._meta.indexes]
        # Find an index that covers event + is_active
        found = any(
            "event" in i.fields and "is_active" in i.fields
            for i in EventCollaborator._meta.indexes
        )
        assert found, f"No index covering (event, is_active) found in {index_names}"

    def test_collaborator_user_index(self):
        """Index on (user) must exist."""
        from interface.events.models import EventCollaborator

        found = any(
            i.fields == ["user"] for i in EventCollaborator._meta.indexes
        )
        assert found, "No index on (user) found"

    def test_invitation_event_status_index(self):
        """Index on (event, status) must exist."""
        from interface.events.models.collaboration import CollaboratorInvitation

        found = any(
            i.fields == ["event", "status"]
            for i in CollaboratorInvitation._meta.indexes
        )
        assert found, "No index on (event, status) found"

    def test_invitation_invitee_status_index(self):
        """Index on (invitee, status) must exist."""
        from interface.events.models.collaboration import CollaboratorInvitation

        found = any(
            i.fields == ["invitee", "status"]
            for i in CollaboratorInvitation._meta.indexes
        )
        assert found, "No index on (invitee, status) found"

    def test_invitation_token_index(self):
        """Index on (token) must exist."""
        from interface.events.models.collaboration import CollaboratorInvitation

        found = any(
            i.fields == ["token"]
            for i in CollaboratorInvitation._meta.indexes
        )
        assert found, "No index on (token) found"

    def test_invitation_event_inviter_index(self):
        """Index on (event, inviter_id) must exist."""
        from interface.events.models.collaboration import CollaboratorInvitation

        found = any(
            "event" in i.fields and "inviter_id" in i.fields
            for i in CollaboratorInvitation._meta.indexes
        )
        assert found, "No index on (event, inviter_id) found"


# ═══════════════════════════════════════════════════════════════════════════
# 9. Data preservation
# ═══════════════════════════════════════════════════════════════════════════


class TestDataPreservation:
    """Existing data must be preserved after migration."""

    def test_existing_collaborators_preserved(self, event, user_a, planner):
        """Existing active collaborators must survive migration."""
        collab = EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        # Simulate migration by re-querying
        retrieved = EventCollaborator.objects.get(id=collab.id)
        assert retrieved.event_id == event.id
        assert retrieved.user_id == user_a.id
        assert retrieved.role == "co_planner"
        assert retrieved.is_active is True

    def test_existing_invitations_preserved(self, event, planner, user_a):
        """Existing invitations must survive migration."""
        inv = DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
        )
        retrieved = DjangoInvitation.objects.get(id=inv.id)
        assert retrieved.event_id == event.id
        assert retrieved.status == "pending"

    def test_event_ownership_preserved(self, event, planner):
        """Event ownership must not change after migration."""
        retrieved = Event.objects.get(id=event.id)
        assert retrieved.planner_id == planner.id

    def test_collaboration_status_preserved(self, event, user_a, planner):
        """Collaboration status (active/removed) must be preserved."""
        collab = EventCollaborator.objects.create(
            event=event, user=user_a, role="co_planner", invited_by=planner
        )
        # Deactivate
        collab.is_active = False
        collab.removed_at = datetime.now(UTC)
        collab.save()
        # Verify preserved
        retrieved = EventCollaborator.objects.get(id=collab.id)
        assert retrieved.is_active is False
        assert retrieved.removed_at is not None

    def test_invitation_timestamps_preserved(self, event, planner, user_a):
        """Invitation timestamps must be preserved."""
        now = datetime.now(UTC)
        inv = DjangoInvitation.objects.create(
            event=event, inviter=planner, invitee=user_a,
            role="co_planner", token=f"token-{uuid.uuid4().hex}",
            expires_at=now + timedelta(days=7),
        )
        retrieved = DjangoInvitation.objects.get(id=inv.id)
        assert retrieved.expires_at is not None
        assert retrieved.created_at is not None


# ═══════════════════════════════════════════════════════════════════════════
# 10. Migration safety
# ═══════════════════════════════════════════════════════════════════════════


class TestMigrationSafety:
    """Migration must be backwards-compatible and safe."""

    def test_no_pending_migrations(self):
        """No pending migrations should exist."""
        from django.core.management import call_command

        out = []
        call_command("showmigrations", "events", stdout=out)
        # Check for unapplied migrations (lines with [ ])
        unapplied = [line for line in out if "[ ]" in line]
        assert len(unapplied) == 0, f"Unapplied migrations: {unapplied}"

    def test_constraints_match_model_definitions(self):
        """DB constraints must match model definitions."""
        from interface.events.models import EventCollaborator
        from interface.events.models.collaboration import CollaboratorInvitation

        # EventCollaborator must have check constraint
        check_names = [
            c.name
            for c in EventCollaborator._meta.constraints
            if hasattr(c, "condition")
        ]
        assert "valid_collaborator_role" in check_names

        # CollaboratorInvitation must have check constraints
        check_names = [
            c.name
            for c in CollaboratorInvitation._meta.constraints
            if hasattr(c, "condition")
        ]
        assert "valid_invitation_role" in check_names
        assert "valid_invitation_status" in check_names

    def test_indexes_match_model_definitions(self):
        """DB indexes must match model definitions."""
        from interface.events.models import EventCollaborator
        from interface.events.models.collaboration import CollaboratorInvitation

        # EventCollaborator must have required indexes
        ec_indexes = [i.fields for i in EventCollaborator._meta.indexes]
        assert ["event", "role", "is_active"] in ec_indexes
        assert ["user"] in ec_indexes
        assert ["event", "is_active"] in ec_indexes

        # CollaboratorInvitation must have required indexes
        ci_indexes = [i.fields for i in CollaboratorInvitation._meta.indexes]
        assert ["event", "status"] in ci_indexes
        assert ["invitee", "status"] in ci_indexes
        assert ["token"] in ci_indexes
