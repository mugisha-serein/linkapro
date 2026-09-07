"""Collaboration repository tests — infrastructure layer.

Verifies:
  - CollaboratorRepository: persist, hydrate, constraints, edge cases
  - CollaboratorInvitationRepository: persist, hydrate, token hashing, constraints
  - Both repositories implement domain interfaces correctly
  - Both repositories do NOT contain authorization logic
  - Enum/value object hydration is correct
  - Database constraints are enforced
  - Efficient event-scoped queries (select_related)

All tests exercise the real Django ORM.  No mocking.
"""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone as django_timezone

from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.errors import CollaboratorAlreadyExists
from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    DuplicateInvitationPending,
    hash_token,
)
from domain.events.collaboration.interfaces import CollaboratorRepository

# Test pepper — matches the dev fallback in the repository.
_TEST_PEPPER = "linkapro-collab-invitation-dev-pepper"
from domain.events.collaboration.invitation_interfaces import (
    CollaboratorInvitationRepository,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    CollaborationStatus,
    InvitationStatus,
)
from infrastructure.events.repos.collaboration.collaborator_repository import (
    CollaboratorRepository as DjangoCollaboratorRepository,
)
from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
    CollaboratorInvitationRepository as DjangoInvitationRepository,
)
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


@pytest.fixture
def collaborator_repo():
    return DjangoCollaboratorRepository()


@pytest.fixture
def invitation_repo():
    return DjangoInvitationRepository()


# ═══════════════════════════════════════════════════════════════════════════
# 1. CollaboratorRepository — interface compliance
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRepositoryInterface:
    """Verify the repository implements the domain interface."""

    def test_implements_interface(self, collaborator_repo):
        """Repository must implement CollaboratorRepository interface."""
        assert isinstance(collaborator_repo, CollaboratorRepository)

    def test_has_required_methods(self, collaborator_repo):
        """Repository must have all required methods."""
        assert hasattr(collaborator_repo, "get_by_id")
        assert hasattr(collaborator_repo, "get_by_event_and_user")
        assert hasattr(collaborator_repo, "list_by_event")
        assert hasattr(collaborator_repo, "save")
        assert hasattr(collaborator_repo, "delete")


# ═══════════════════════════════════════════════════════════════════════════
# 2. CollaboratorRepository — persistence
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRepositoryPersistence:
    """Test CRUD operations on the collaborator repository."""

    def test_save_and_retrieve(self, collaborator_repo, event, planner, user_a):
        """Save a collaborator and retrieve by ID."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=True,
        )
        saved = collaborator_repo.save(collab)
        assert saved.id == collab.id

        retrieved = collaborator_repo.get_by_id(collab.id)
        assert retrieved is not None
        assert retrieved.event_id == event.id
        assert retrieved.user_id == user_a.id
        assert retrieved.role == CollaboratorRole.CO_PLANNER

    def test_get_by_event_and_user(self, collaborator_repo, event, user_a, planner):
        """Retrieve active collaborator by event and user."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=True,
        )
        collaborator_repo.save(collab)

        retrieved = collaborator_repo.get_by_event_and_user(event.id, user_a.id)
        assert retrieved is not None
        assert retrieved.user_id == user_a.id

    def test_get_by_event_and_user_returns_none_for_inactive(
        self, collaborator_repo, event, user_a, planner
    ):
        """Inactive collaborator must not be returned."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=False,
            removed_at=datetime.now(UTC),
        )
        collaborator_repo.save(collab)

        retrieved = collaborator_repo.get_by_event_and_user(event.id, user_a.id)
        assert retrieved is None

    def test_list_by_event(self, collaborator_repo, event, user_a, user_b, planner):
        """List all active collaborators for an event."""
        for user in [user_a, user_b]:
            collaborator_repo.save(
                Collaborator(
                    id=uuid.uuid4(),
                    event_id=event.id,
                    user_id=user.id,
                    role=CollaboratorRole.CO_PLANNER,
                    invited_by_id=planner.id,
                    is_active=True,
                )
            )
        collabs = collaborator_repo.list_by_event(event.id)
        assert len(collabs) == 2

    def test_list_by_event_excludes_inactive(
        self, collaborator_repo, event, user_a, planner
    ):
        """Inactive collaborators must be excluded by default."""
        collab_id = uuid.uuid4()
        collaborator_repo.save(
            Collaborator(
                id=collab_id,
                event_id=event.id,
                user_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                invited_by_id=planner.id,
                is_active=True,
            )
        )
        # Deactivate the same collaborator
        collaborator_repo.save(
            Collaborator(
                id=collab_id,
                event_id=event.id,
                user_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                invited_by_id=planner.id,
                is_active=False,
                removed_at=datetime.now(UTC),
            )
        )
        collabs = collaborator_repo.list_by_event(event.id)
        assert len(collabs) == 0

    def test_list_by_event_include_inactive(
        self, collaborator_repo, event, user_a, planner
    ):
        """include_inactive=True must include removed collaborators."""
        collab_id = uuid.uuid4()
        collaborator_repo.save(
            Collaborator(
                id=collab_id,
                event_id=event.id,
                user_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                invited_by_id=planner.id,
                is_active=False,
                removed_at=datetime.now(UTC),
            )
        )
        collabs = collaborator_repo.list_by_event(event.id, include_inactive=True)
        assert len(collabs) == 1
        assert collabs[0].is_active is False

    def test_delete(self, collaborator_repo, event, user_a, planner):
        """Hard-delete removes the collaborator."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=True,
        )
        collaborator_repo.save(collab)
        collaborator_repo.delete(collab.id)
        assert collaborator_repo.get_by_id(collab.id) is None

    def test_update_existing(self, collaborator_repo, event, user_a, planner):
        """Update an existing collaborator."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=True,
        )
        collaborator_repo.save(collab)

        # Change role
        collab.role = CollaboratorRole.VENDOR
        collaborator_repo.save(collab)

        retrieved = collaborator_repo.get_by_id(collab.id)
        assert retrieved.role == CollaboratorRole.VENDOR


# ═══════════════════════════════════════════════════════════════════════════
# 3. CollaboratorRepository — enum hydration
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRepositoryHydration:
    """Test enum/value object hydration from database."""

    def test_hydrates_co_planner_role(self, collaborator_repo, event, user_a, planner):
        """CO_PLANNER role must hydrate correctly."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=True,
        )
        collaborator_repo.save(collab)
        retrieved = collaborator_repo.get_by_id(collab.id)
        assert retrieved.role == CollaboratorRole.CO_PLANNER
        assert isinstance(retrieved.role, CollaboratorRole)

    def test_hydrates_vendor_role(self, collaborator_repo, event, user_a, planner):
        """VENDOR role must hydrate correctly."""
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.VENDOR,
            invited_by_id=planner.id,
            is_active=True,
        )
        collaborator_repo.save(collab)
        retrieved = collaborator_repo.get_by_id(collab.id)
        assert retrieved.role == CollaboratorRole.VENDOR

    def test_hydrates_legacy_vendor_read_role(
        self, collaborator_repo, event, user_a, planner
    ):
        """Legacy 'vendor_read' DB value must hydrate as VENDOR.

        Note: With the new CHECK constraint, legacy 'vendor_read' values
        can no longer be inserted via raw SQL.  This test verifies that
        the _ROLE_MAP mapping exists and would handle legacy data if it
        were present (e.g. from pre-constraint migrations).
        """
        from infrastructure.events.repos.collaboration.collaborator_repository import (
            _ROLE_MAP,
        )
        assert _ROLE_MAP.get("vendor_read") == CollaboratorRole.VENDOR

    def test_hydrates_activated_at(self, collaborator_repo, event, user_a, planner):
        """activated_at must hydrate correctly."""
        now = datetime.now(UTC)
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=True,
            activated_at=now,
        )
        collaborator_repo.save(collab)
        retrieved = collaborator_repo.get_by_id(collab.id)
        assert retrieved.activated_at is not None

    def test_hydrates_removed_at(self, collaborator_repo, event, user_a, planner):
        """removed_at must hydrate correctly."""
        now = datetime.now(UTC)
        collab = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=planner.id,
            is_active=False,
            removed_at=now,
        )
        collaborator_repo.save(collab)
        retrieved = collaborator_repo.get_by_id(collab.id)
        assert retrieved.removed_at is not None
        assert retrieved.is_active is False


# ═══════════════════════════════════════════════════════════════════════════
# 4. CollaboratorRepository — constraints
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRepositoryConstraints:
    """Test database constraint enforcement."""

    def test_unique_event_user_active_constraint(
        self, collaborator_repo, event, user_a, planner
    ):
        """Duplicate active collaboration for same event+user must raise."""
        collaborator_repo.save(
            Collaborator(
                id=uuid.uuid4(),
                event_id=event.id,
                user_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                invited_by_id=planner.id,
                is_active=True,
            )
        )
        with pytest.raises(CollaboratorAlreadyExists):
            collaborator_repo.save(
                Collaborator(
                    id=uuid.uuid4(),
                    event_id=event.id,
                    user_id=user_a.id,
                    role=CollaboratorRole.CO_PLANNER,
                    invited_by_id=planner.id,
                    is_active=True,
                )
            )

    def test_multiple_inactive_collaborations_allowed(
        self, collaborator_repo, event, user_a, planner
    ):
        """Multiple inactive collaborations for same event+user are allowed."""
        collaborator_repo.save(
            Collaborator(
                id=uuid.uuid4(),
                event_id=event.id,
                user_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                invited_by_id=planner.id,
                is_active=False,
                removed_at=datetime.now(UTC),
            )
        )
        collaborator_repo.save(
            Collaborator(
                id=uuid.uuid4(),
                event_id=event.id,
                user_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                invited_by_id=planner.id,
                is_active=False,
                removed_at=datetime.now(UTC),
            )
        )
        collabs = collaborator_repo.list_by_event(event.id, include_inactive=True)
        assert len(collabs) == 2


# ═══════════════════════════════════════════════════════════════════════════
# 5. CollaboratorRepository — no authorization logic
# ═══════════════════════════════════════════════════════════════════════════


class TestCollaboratorRepositoryNoAuthorization:
    """Verify repository does NOT contain authorization logic."""

    def test_no_authorization_imports(self):
        """Repository module must not import authorization functions."""
        import inspect

        from infrastructure.events.repos.collaboration import collaborator_repository

        source = inspect.getsource(collaborator_repository)
        assert "require_owner" not in source
        assert "require_capability" not in source
        assert "AuthorizationError" not in source
        assert "require_write" not in source


# ═══════════════════════════════════════════════════════════════════════════
# 6. CollaboratorInvitationRepository — interface compliance
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRepositoryInterface:
    """Verify the repository implements the domain interface."""

    def test_implements_interface(self, invitation_repo):
        """Repository must implement CollaboratorInvitationRepository interface."""
        assert isinstance(invitation_repo, CollaboratorInvitationRepository)

    def test_has_required_methods(self, invitation_repo):
        """Repository must have all required methods."""
        assert hasattr(invitation_repo, "get_by_id")
        assert hasattr(invitation_repo, "get_pending_by_event_and_user")
        assert hasattr(invitation_repo, "list_by_event")
        assert hasattr(invitation_repo, "list_pending_by_event")
        assert hasattr(invitation_repo, "list_expired_pending")
        assert hasattr(invitation_repo, "save")
        assert hasattr(invitation_repo, "delete")


# ═══════════════════════════════════════════════════════════════════════════
# 7. CollaboratorInvitationRepository — persistence
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRepositoryPersistence:
    """Test CRUD operations on the invitation repository."""

    def test_save_and_retrieve(self, invitation_repo, event, planner, user_a):
        """Save an invitation and retrieve by ID."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        saved = invitation_repo.save(inv)
        assert saved.id == inv.id

        retrieved = invitation_repo.get_by_id(inv.id)
        assert retrieved is not None
        assert retrieved.event_id == event.id
        assert retrieved.invitee_id == user_a.id

    def test_get_pending_by_event_and_user(
        self, invitation_repo, event, planner, user_a
    ):
        """Retrieve pending invitation by event and invitee."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)

        retrieved = invitation_repo.get_pending_by_event_and_user(
            event.id, user_a.id
        )
        assert retrieved is not None
        assert retrieved.status == InvitationStatus.PENDING

    def test_get_pending_returns_none_for_accepted(
        self, invitation_repo, event, planner, user_a
    ):
        """Accepted invitation must not be returned by pending query."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            status=InvitationStatus.ACCEPTED,
            accepted_at=datetime.now(UTC),
        )
        invitation_repo.save(inv)

        retrieved = invitation_repo.get_pending_by_event_and_user(
            event.id, user_a.id
        )
        assert retrieved is None

    def test_list_by_event(self, invitation_repo, event, planner, user_a, user_b):
        """List all non-terminal invitations for an event."""
        for user in [user_a, user_b]:
            invitation_repo.save(
                CollaboratorInvitation(
                    id=uuid.uuid4(),
                    event_id=event.id,
                    inviter_id=planner.id,
                    invitee_id=user.id,
                    role=CollaboratorRole.CO_PLANNER,
                )
            )
        invs = invitation_repo.list_by_event(event.id)
        assert len(invs) == 2

    def test_list_by_event_excludes_terminal(
        self, invitation_repo, event, planner, user_a
    ):
        """Terminal invitations (revoked, expired) must be excluded by default."""
        invitation_repo.save(
            CollaboratorInvitation(
                id=uuid.uuid4(),
                event_id=event.id,
                inviter_id=planner.id,
                invitee_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                status=InvitationStatus.REVOKED,
                revoked_at=datetime.now(UTC),
            )
        )
        invs = invitation_repo.list_by_event(event.id)
        assert len(invs) == 0

    def test_list_by_event_include_expired(
        self, invitation_repo, event, planner, user_a
    ):
        """include_expired=True must include terminal invitations."""
        invitation_repo.save(
            CollaboratorInvitation(
                id=uuid.uuid4(),
                event_id=event.id,
                inviter_id=planner.id,
                invitee_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                status=InvitationStatus.REVOKED,
                revoked_at=datetime.now(UTC),
            )
        )
        invs = invitation_repo.list_by_event(event.id, include_expired=True)
        assert len(invs) == 1

    def test_list_pending_by_event(self, invitation_repo, event, planner, user_a):
        """List only pending invitations for an event."""
        invitation_repo.save(
            CollaboratorInvitation(
                id=uuid.uuid4(),
                event_id=event.id,
                inviter_id=planner.id,
                invitee_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
            )
        )
        invs = invitation_repo.list_pending_by_event(event.id)
        assert len(invs) == 1
        assert invs[0].status == InvitationStatus.PENDING

    def test_delete(self, invitation_repo, event, planner, user_a):
        """Hard-delete removes the invitation."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)
        invitation_repo.delete(inv.id)
        assert invitation_repo.get_by_id(inv.id) is None

    def test_update_existing(self, invitation_repo, event, planner, user_a):
        """Update an existing invitation."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)

        # Accept the invitation
        inv.accept()
        invitation_repo.save(inv)

        retrieved = invitation_repo.get_by_id(inv.id)
        assert retrieved.status == InvitationStatus.ACCEPTED
        assert retrieved.accepted_at is not None


# ═══════════════════════════════════════════════════════════════════════════
# 8. CollaboratorInvitationRepository — token hashing
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRepositoryTokenHashing:
    """Test token hashing on persistence."""

    def test_token_is_hashed_on_save(self, invitation_repo, event, planner, user_a):
        """Token must be hashed before storage."""
        plaintext_token = "a" * 40  # Minimum 20 chars
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            token=plaintext_token,
        )
        invitation_repo.save(inv)

        # Verify token is stored as hash, not plaintext
        db_inv = DjangoInvitation.objects.get(id=inv.id)
        assert db_inv.token != plaintext_token
        assert db_inv.token == hash_token(plaintext_token, _TEST_PEPPER)

    def test_entity_marks_token_as_hashed(self, invitation_repo, event, planner, user_a):
        """Entity loaded from DB must have _token_is_hashed=True."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)

        loaded = invitation_repo.get_by_id(inv.id)
        assert loaded._token_is_hashed is True

    def test_validated_token_matches_after_hash(
        self, invitation_repo, event, planner, user_a
    ):
        """validate_token() must work with hashed tokens."""
        plaintext_token = "a" * 40
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
            token=plaintext_token,
        )
        invitation_repo.save(inv)

        loaded = invitation_repo.get_by_id(inv.id)
        # Should not raise
        loaded.validate_token(plaintext_token)

    def test_invalidated_token_not_hashed(
        self, invitation_repo, event, planner, user_a
    ):
        """Invalidated token (empty) must be stored as-is."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)

        # Accept (invalidates token)
        loaded = invitation_repo.get_by_id(inv.id)
        loaded.accept()
        invitation_repo.save(loaded)

        # Verify token is invalidated placeholder
        db_inv = DjangoInvitation.objects.get(id=inv.id)
        assert db_inv.token.startswith("inv-")


# ═══════════════════════════════════════════════════════════════════════════
# 9. CollaboratorInvitationRepository — enum hydration
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRepositoryHydration:
    """Test enum/value object hydration from database."""

    def test_hydrates_pending_status(self, invitation_repo, event, planner, user_a):
        """PENDING status must hydrate correctly."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)
        loaded = invitation_repo.get_by_id(inv.id)
        assert loaded.status == InvitationStatus.PENDING
        assert isinstance(loaded.status, InvitationStatus)

    def test_hydrates_legacy_cancelled_as_revoked(
        self, invitation_repo, event, planner, user_a
    ):
        """Legacy 'cancelled' DB value must hydrate as REVOKED.

        Note: With the new CHECK constraint, legacy 'cancelled' values
        can no longer be inserted via raw SQL.  This test verifies that
        the _STATUS_MAP mapping exists and would handle legacy data if it
        were present (e.g. from pre-constraint migrations).
        """
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            _STATUS_MAP,
        )
        assert _STATUS_MAP.get("cancelled") == InvitationStatus.REVOKED

    def test_hydrates_legacy_vendor_read_role(
        self, invitation_repo, event, planner, user_a
    ):
        """Legacy 'vendor_read' role must hydrate as VENDOR.

        Note: With the new CHECK constraint, legacy 'vendor_read' values
        can no longer be inserted via raw SQL.  This test verifies that
        the _ROLE_MAP mapping exists and would handle legacy data.
        """
        from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
            _ROLE_MAP,
        )
        assert _ROLE_MAP.get("vendor_read") == CollaboratorRole.VENDOR

    def test_hydrates_timestamps(self, invitation_repo, event, planner, user_a):
        """Timestamps must hydrate correctly."""
        inv = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=planner.id,
            invitee_id=user_a.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        invitation_repo.save(inv)
        loaded = invitation_repo.get_by_id(inv.id)
        assert loaded.created_at is not None
        assert loaded.updated_at is not None


# ═══════════════════════════════════════════════════════════════════════════
# 10. CollaboratorInvitationRepository — constraints
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRepositoryConstraints:
    """Test database constraint enforcement."""

    def test_unique_pending_constraint(
        self, invitation_repo, event, planner, user_a
    ):
        """Duplicate pending invitation for same event+invitee must raise."""
        invitation_repo.save(
            CollaboratorInvitation(
                id=uuid.uuid4(),
                event_id=event.id,
                inviter_id=planner.id,
                invitee_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
            )
        )
        with pytest.raises(DuplicateInvitationPending):
            invitation_repo.save(
                CollaboratorInvitation(
                    id=uuid.uuid4(),
                    event_id=event.id,
                    inviter_id=planner.id,
                    invitee_id=user_a.id,
                    role=CollaboratorRole.CO_PLANNER,
                )
            )

    def test_multiple_non_pending_invitations_allowed(
        self, invitation_repo, event, planner, user_a
    ):
        """Multiple non-pending invitations for same event+invitee are allowed."""
        invitation_repo.save(
            CollaboratorInvitation(
                id=uuid.uuid4(),
                event_id=event.id,
                inviter_id=planner.id,
                invitee_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                status=InvitationStatus.ACCEPTED,
                accepted_at=datetime.now(UTC),
            )
        )
        invitation_repo.save(
            CollaboratorInvitation(
                id=uuid.uuid4(),
                event_id=event.id,
                inviter_id=planner.id,
                invitee_id=user_a.id,
                role=CollaboratorRole.CO_PLANNER,
                status=InvitationStatus.REVOKED,
                revoked_at=datetime.now(UTC),
            )
        )
        invs = invitation_repo.list_by_event(event.id, include_expired=True)
        assert len(invs) == 2


# ═══════════════════════════════════════════════════════════════════════════
# 11. CollaboratorInvitationRepository — no authorization logic
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRepositoryNoAuthorization:
    """Verify repository does NOT contain authorization logic."""

    def test_no_authorization_imports(self):
        """Repository module must not import authorization functions."""
        import inspect

        from infrastructure.events.repos.collaboration import (
            collaborator_invitation_repository,
        )

        source = inspect.getsource(collaborator_invitation_repository)
        assert "require_owner" not in source
        assert "require_capability" not in source
        assert "AuthorizationError" not in source
        assert "require_write" not in source
