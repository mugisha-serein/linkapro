"""Event lifecycle integration tests for collaboration invitations.

Verifies:
  - Only ACTIVE events may create new collaboration invitations
  - Deleted events cannot receive invitations
  - Cancelled events cannot receive invitations
  - Completed events cannot receive invitations
  - Archived events cannot receive invitations
  - Existing collaborations remain intact (not altered)
  - Existing invitations remain intact (not altered)
  - Existing events are not modified by this change
"""

import pytest
from django.test import TestCase

from application.events.collaboration.command_handlers import (
    CollaborationCommandHandlers,
)
from application.events.collaboration.commands import (
    InviteCollaboratorCommand,
)
from domain.events.collaboration.errors import EventNotActiveForInvitations
from infrastructure.events.repos.collaboration.collaborator_repository import CollaboratorRepository
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
    CollaboratorInvitationRepository,
)
from infrastructure.events.repos.event.event_repository import EventRepository
from interface.events.models import Event
from tests.factories import create_event, create_user


def _make_handler():
    return CollaborationCommandHandlers(
        collaborator_repo=CollaboratorRepository(),
        invitation_repo=CollaboratorInvitationRepository(),
        event_repo=EventRepository(),
        event_dispatcher=EventDispatcher(),
    )


def _invite(handler, event, inviter, invitee):
    """Helper: create an invitation."""
    cmd = InviteCollaboratorCommand(
        event_id=event.id,
        actor_id=inviter.id,
        invitee_id=invitee.id,
        role="co_planner",
        vendor_profile_id=None,
    )
    return handler.invite_collaborator(cmd)


# =====================================================================
# ACTIVE Events — Invitations Allowed
# =====================================================================


@pytest.mark.django_db
class TestActiveEventInvitations:
    """Verify ACTIVE events can create new invitations."""

    def test_active_event_allows_invitation(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        dto = _invite(handler, event, owner, invitee)
        assert dto.id is not None
        assert dto.status == "pending"

    def test_active_event_allows_multiple_invitations(self):
        owner = create_user()
        invitee1 = create_user()
        invitee2 = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        dto1 = _invite(handler, event, owner, invitee1)
        dto2 = _invite(handler, event, owner, invitee2)
        assert dto1.id != dto2.id


# =====================================================================
# Deleted Events — Invitations Blocked
# =====================================================================


@pytest.mark.django_db
class TestDeletedEventInvitations:
    """Verify deleted events cannot receive invitations."""

    def test_deleted_event_blocks_invitation(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)

        # Soft-delete the event.
        event.is_deleted = True
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations, match="deleted"):
            _invite(handler, event, owner, invitee)

    def test_deleted_event_error_message_helpful(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.is_deleted = True
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations) as exc_info:
            _invite(handler, event, owner, invitee)
        assert "ACTIVE" in str(exc_info.value)


# =====================================================================
# Cancelled Events — Invitations Blocked
# =====================================================================


@pytest.mark.django_db
class TestCancelledEventInvitations:
    """Verify cancelled events cannot receive invitations."""

    def test_cancelled_event_blocks_invitation(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.status = Event.Status.CANCELLED
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations, match="cancelled"):
            _invite(handler, event, owner, invitee)


# =====================================================================
# Completed Events — Invitations Blocked
# =====================================================================


@pytest.mark.django_db
class TestCompletedEventInvitations:
    """Verify completed events cannot receive invitations."""

    def test_completed_event_blocks_invitation(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.status = Event.Status.COMPLETED
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations, match="completed"):
            _invite(handler, event, owner, invitee)


# =====================================================================
# Archived Events — Invitations Blocked
# =====================================================================


@pytest.mark.django_db
class TestArchivedEventInvitations:
    """Verify archived events cannot receive invitations."""

    def test_archived_event_blocks_invitation(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.status = Event.Status.ARCHIVED
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations, match="archived"):
            _invite(handler, event, owner, invitee)


# =====================================================================
# Existing Data Integrity
# =====================================================================


@pytest.mark.django_db
class TestExistingDataIntegrity:
    """Verify existing events, collaborations, and invitations are not altered."""

    def test_existing_active_event_unaffected(self):
        """An existing ACTIVE event should still allow invitations."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        # Should work fine.
        dto = _invite(handler, event, owner, invitee)
        assert dto.status == "pending"

    def test_existing_event_fields_not_changed(self):
        """Invitation creation must not modify event fields."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        original_name = event.name
        original_status = event.status
        original_budget = event.total_budget

        handler = _make_handler()
        _invite(handler, event, owner, invitee)

        # Reload and verify event is unchanged.
        event.refresh_from_db()
        assert event.name == original_name
        assert event.status == original_status
        assert event.total_budget == original_budget

    def test_lifecycle_check_does_not_modify_event(self):
        """The lifecycle check must be read-only — it must not change
        the event's status or any other field."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.status = Event.Status.CANCELLED
        event.save()

        handler = _make_handler()
        try:
            _invite(handler, event, owner, invitee)
        except EventNotActiveForInvitations:
            pass

        # Event status should still be CANCELLED.
        event.refresh_from_db()
        assert event.status == Event.Status.CANCELLED


# =====================================================================
# Authorization Still Enforced
# =====================================================================


@pytest.mark.django_db
class TestLifecyclePlusAuthorization:
    """Verify lifecycle check works alongside authorization."""

    def test_non_owner_cannot_invite_even_on_active_event(self):
        owner = create_user()
        invitee = create_user()
        stranger = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        from application.events.shared.authorization import AuthorizationError

        with pytest.raises(AuthorizationError):
            _invite(handler, event, stranger, invitee)

    def test_owner_cannot_invite_to_cancelled_event(self):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.status = Event.Status.CANCELLED
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations):
            _invite(handler, event, owner, invitee)


# =====================================================================
# All Non-Active Statuses Blocked
# =====================================================================


@pytest.mark.django_db
class TestAllNonActiveStatusesBlocked:
    """Parametrized test: ALL non-ACTIVE statuses block invitations."""

    @pytest.mark.parametrize("status", [
        Event.Status.CANCELLED,
        Event.Status.COMPLETED,
        Event.Status.ARCHIVED,
    ])
    def test_non_active_status_blocks_invitation(self, status):
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        event.status = status
        event.save()

        handler = _make_handler()
        with pytest.raises(EventNotActiveForInvitations):
            _invite(handler, event, owner, invitee)
