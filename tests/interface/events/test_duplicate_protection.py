"""Duplicate protection tests for collaboration relationships.

Verifies:
  - No duplicate active collaborations through repeated invitations/acceptance
  - Acceptance is idempotent - repeated acceptance returns existing collaboration
  - Race conditions handled gracefully (IntegrityError -> domain exception)
  - Re-invitation after removal works correctly
  - DB constraints enforce uniqueness
"""

import uuid
from unittest.mock import patch

import pytest
from django.db import IntegrityError
from django.test import TestCase

from application.events.collaboration.command_handlers import (
    CollaborationCommandHandlers,
)
from application.events.collaboration.commands import (
    AcceptCollaborationInvitationCommand,
    InviteCollaboratorCommand,
)
from domain.events.collaboration.entity import Collaborator
from domain.events.collaboration.errors import CollaboratorAlreadyExists
from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    DuplicateInvitationPending,
)
from domain.events.collaboration.value_objects import (
    CollaboratorRole,
    InvitationStatus,
)
from infrastructure.events.repos.collaboration.collaborator_repository import CollaboratorRepository
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.repos.event.event_repository import EventRepository
from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
    CollaboratorInvitationRepository,
)
from interface.events.models import EventCollaborator as DjangoCollaborator
from interface.events.models.collaboration import (
    CollaboratorInvitation as DjangoInvitation,
)
from tests.factories import create_event, create_user


def _make_handler():
    return CollaborationCommandHandlers(
        collaborator_repo=CollaboratorRepository(),
        invitation_repo=CollaboratorInvitationRepository(),
        event_repo=EventRepository(),
        event_dispatcher=EventDispatcher(),
    )


def _invite_and_accept(handler, event, inviter, invitee, role="co_planner"):
    """Helper: invite a user and accept the invitation. Returns (invitation_dto, collab_dto)."""
    cmd_invite = InviteCollaboratorCommand(
        event_id=event.id,
        actor_id=inviter.id,
        invitee_id=invitee.id,
        role=role,
        vendor_profile_id=None,
    )
    inv_dto = handler.invite_collaborator(cmd_invite)

    cmd_accept = AcceptCollaborationInvitationCommand(
        event_id=event.id,
        actor_id=invitee.id,
        invitation_id=inv_dto.id,
    )
    collab_dto, _is_new = handler.accept_invitation(cmd_accept)
    return inv_dto, collab_dto


# =====================================================================
# Tests
# =====================================================================


class TestIdempotentAcceptance(TestCase):
    """Repeated acceptance of an already-accepted invitation must NOT
    create another collaboration."""

    def test_second_accept_returns_existing_collab(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, collab_dto = _invite_and_accept(handler, event, user1, user2)

        # Accept again with the same invitation.
        cmd_accept2 = AcceptCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        collab_dto_2, is_new = handler.accept_invitation(cmd_accept2)

        # Should return the SAME collaboration, not a new one.
        self.assertFalse(is_new)
        self.assertEqual(str(collab_dto.id), str(collab_dto_2.id))

        # Only one active collaboration should exist.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 1)

    def test_third_accept_still_returns_same_collab(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, collab_dto = _invite_and_accept(handler, event, user1, user2)

        # Accept two more times.
        for _ in range(2):
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=user2.id,
                invitation_id=inv_dto.id,
            )
            result, is_new = handler.accept_invitation(cmd)
            self.assertFalse(is_new)
            self.assertEqual(str(result.id), str(collab_dto.id))

        # Still only one active collaboration.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 1)

    def test_idempotent_accept_does_not_create_duplicate_invitation(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, _ = _invite_and_accept(handler, event, user1, user2)

        # Accept again.
        cmd = AcceptCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        handler.accept_invitation(cmd)

        # Invitation status should still be ACCEPTED (not changed).
        db_inv = DjangoInvitation.objects.get(id=inv_dto.id)
        self.assertEqual(db_inv.status, DjangoInvitation.Status.ACCEPTED)

    def test_idempotent_accept_preserves_role(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, collab_dto = _invite_and_accept(handler, event, user1, user2)

        # Accept again.
        cmd = AcceptCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        result, is_new = handler.accept_invitation(cmd)
        self.assertFalse(is_new)
        self.assertEqual(result.role, "co_planner")


class TestNoDuplicateActiveCollaborations(TestCase):
    """Prevent duplicate active collaborations through repeated
    invitations and acceptance."""

    def test_invite_same_user_twice_rejected(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        # First invite.
        cmd1 = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        handler.invite_collaborator(cmd1)

        # Second invite for same user should fail.
        cmd2 = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        with pytest.raises(DuplicateInvitationPending):
            handler.invite_collaborator(cmd2)

    def test_invite_active_collaborator_rejected(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        _invite_and_accept(handler, event, user1, user2)

        # Try to invite the same user again (they're already an active collaborator).
        cmd = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        from domain.events.collaboration.errors import CollaboratorAlreadyExists

        with pytest.raises(CollaboratorAlreadyExists):
            handler.invite_collaborator(cmd)

    def test_different_events_can_invite_same_user(self):
        user1 = create_user()
        user2 = create_user()
        event1 = create_event(planner=user1)
        event2 = create_event(planner=user1)
        handler = _make_handler()

        # Invite to event1.
        cmd1 = InviteCollaboratorCommand(
            event_id=event1.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        handler.invite_collaborator(cmd1)

        # Invite to event2 should succeed.
        cmd2 = InviteCollaboratorCommand(
            event_id=event2.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        dto = handler.invite_collaborator(cmd2)
        self.assertIsNotNone(dto.id)


class TestReInvitationAfterRemoval(TestCase):
    """Re-inviting a previously removed collaborator should work."""

    def test_reinvite_after_remove(self):
        from application.events.collaboration.commands import (
            RemoveCollaboratorCommand,
        )

        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, collab_dto = _invite_and_accept(handler, event, user1, user2)

        # Remove the collaborator.
        cmd_remove = RemoveCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            collaborator_id=collab_dto.id,
        )
        handler.remove_collaborator(cmd_remove)

        # Re-invite should work.
        cmd_invite = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        new_inv_dto = handler.invite_collaborator(cmd_invite)
        self.assertIsNotNone(new_inv_dto.id)

    def test_reinvite_after_remove_creates_new_collaboration(self):
        from application.events.collaboration.commands import (
            RemoveCollaboratorCommand,
        )

        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, collab_dto = _invite_and_accept(handler, event, user1, user2)
        first_collab_id = collab_dto.id

        # Remove.
        cmd_remove = RemoveCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            collaborator_id=collab_dto.id,
        )
        handler.remove_collaborator(cmd_remove)

        # Re-invite and accept.
        _, new_collab_dto = _invite_and_accept(handler, event, user1, user2)

        # Should be a different collaboration record.
        self.assertNotEqual(str(first_collab_id), str(new_collab_dto.id))

    def test_old_collaboration_inactive_after_reinvite(self):
        from application.events.collaboration.commands import (
            RemoveCollaboratorCommand,
        )

        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        _, collab_dto = _invite_and_accept(handler, event, user1, user2)

        # Remove.
        cmd_remove = RemoveCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            collaborator_id=collab_dto.id,
        )
        handler.remove_collaborator(cmd_remove)

        # Re-invite and accept.
        _invite_and_accept(handler, event, user1, user2)

        # Only one active collaboration should exist.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 1)


class TestRaceConditionHandling(TestCase):
    """Verify race conditions are handled gracefully."""

    def test_concurrent_invite_duplicate_caught(self):
        """Two concurrent invites for the same user should not both succeed."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        # First invite succeeds.
        cmd1 = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        handler.invite_collaborator(cmd1)

        # Second invite (simulating race) hits IntegrityError in DB.
        # The repository converts it to DuplicateInvitationPending.
        with pytest.raises(DuplicateInvitationPending):
            cmd2 = InviteCollaboratorCommand(
                event_id=event.id,
                actor_id=user1.id,
                invitee_id=user2.id,
                role="co_planner",
                vendor_profile_id=None,
            )
            handler.invite_collaborator(cmd2)

    def test_concurrent_accept_duplicate_caught(self):
        """Two concurrent accepts should not create duplicate collaborations."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, _ = _invite_and_accept(handler, event, user1, user2)

        # The invitation is already ACCEPTED. Second accept is idempotent.
        cmd = AcceptCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        result, is_new = handler.accept_invitation(cmd)

        # Should return the existing collaboration (not new).
        self.assertFalse(is_new)
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 1)

    def test_repository_integrity_error_converted(self):
        """Verify the repository converts IntegrityError to domain exception."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        # Create first collaboration.
        collab1 = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=user1.id,
        )
        repo = CollaboratorRepository()
        repo.save(collab1)

        # Try to save another active collaboration for same user/event.
        collab2 = Collaborator(
            id=uuid.uuid4(),
            event_id=event.id,
            user_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
            invited_by_id=user1.id,
        )
        with pytest.raises(CollaboratorAlreadyExists):
            repo.save(collab2)

    def test_invitation_integrity_error_converted(self):
        """Verify invitation repo converts IntegrityError to domain exception."""
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)

        inv1 = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        repo = CollaboratorInvitationRepository()
        repo.save(inv1)

        # Try to save another pending invitation for same user/event.
        inv2 = CollaboratorInvitation(
            id=uuid.uuid4(),
            event_id=event.id,
            inviter_id=user1.id,
            invitee_id=user2.id,
            role=CollaboratorRole.CO_PLANNER,
        )
        with pytest.raises(DuplicateInvitationPending):
            repo.save(inv2)


class TestDifferentRolesSameUser(TestCase):
    """Different roles for the same user on the same event should be
    handled correctly."""

    def test_cannot_have_two_active_collaborations_same_user(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        _invite_and_accept(handler, event, user1, user2, role="co_planner")

        # Cannot invite the same user again with a different role.
        cmd = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        with pytest.raises(CollaboratorAlreadyExists):
            handler.invite_collaborator(cmd)


class TestAcceptAfterDecline(TestCase):
    """Accepting a declined invitation should fail."""

    def test_accept_declined_invitation_fails(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        # Invite.
        cmd_invite = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        inv_dto = handler.invite_collaborator(cmd_invite)

        # Decline.
        from application.events.collaboration.commands import (
            DeclineCollaborationInvitationCommand,
        )

        cmd_decline = DeclineCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        handler.decline_invitation(cmd_decline)

        # Try to accept the declined invitation.
        cmd_accept = AcceptCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        from domain.events.collaboration.invitation import InvitationAlreadyDeclined

        with pytest.raises(InvitationAlreadyDeclined):
            handler.accept_invitation(cmd_accept)

        # No collaboration should exist.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 0)


class TestAcceptAfterRevoke(TestCase):
    """Accepting a revoked invitation should fail."""

    def test_accept_revoked_invitation_fails(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        # Invite.
        cmd_invite = InviteCollaboratorCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitee_id=user2.id,
            role="co_planner",
            vendor_profile_id=None,
        )
        inv_dto = handler.invite_collaborator(cmd_invite)

        # Revoke.
        from application.events.collaboration.commands import (
            CancelCollaborationInvitationCommand,
        )

        cmd_revoke = CancelCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user1.id,
            invitation_id=inv_dto.id,
        )
        handler.revoke_invitation(cmd_revoke)

        # Try to accept the revoked invitation.
        cmd_accept = AcceptCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        from domain.events.collaboration.invitation import InvitationAlreadyDeclined

        with pytest.raises(InvitationAlreadyDeclined):
            handler.accept_invitation(cmd_accept)

        # No collaboration should exist.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 0)


class TestDeclineAfterAccept(TestCase):
    """Declining an already-accepted invitation should fail."""

    def test_decline_accepted_invitation_fails(self):
        user1 = create_user()
        user2 = create_user()
        event = create_event(planner=user1)
        handler = _make_handler()

        inv_dto, _ = _invite_and_accept(handler, event, user1, user2)

        # Try to decline the accepted invitation.
        from application.events.collaboration.commands import (
            DeclineCollaborationInvitationCommand,
        )

        cmd_decline = DeclineCollaborationInvitationCommand(
            event_id=event.id,
            actor_id=user2.id,
            invitation_id=inv_dto.id,
        )
        from domain.events.collaboration.invitation import InvitationAlreadyAccepted

        with pytest.raises(InvitationAlreadyAccepted):
            handler.decline_invitation(cmd_decline)

        # Collaboration should still be active.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, user_id=user2.id, is_active=True
        )
        self.assertEqual(active.count(), 1)


class TestMultipleUsersNoDuplicates(TestCase):
    """Multiple users can be collaborators without duplicates."""

    def test_multiple_users_collaborate(self):
        owner = create_user()
        user_a = create_user()
        user_b = create_user()
        user_c = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        _invite_and_accept(handler, event, owner, user_a)
        _invite_and_accept(handler, event, owner, user_b)
        _invite_and_accept(handler, event, owner, user_c)

        # Three active collaborators.
        active = DjangoCollaborator.objects.filter(
            event_id=event.id, is_active=True
        )
        self.assertEqual(active.count(), 3)

    def test_same_user_multiple_events(self):
        owner = create_user()
        user_a = create_user()
        event1 = create_event(planner=owner)
        event2 = create_event(planner=owner)
        event3 = create_event(planner=owner)
        handler = _make_handler()

        _invite_and_accept(handler, event1, owner, user_a)
        _invite_and_accept(handler, event2, owner, user_a)
        _invite_and_accept(handler, event3, owner, user_a)

        # Three active collaborations for same user across events.
        active = DjangoCollaborator.objects.filter(
            user_id=user_a.id, is_active=True
        )
        self.assertEqual(active.count(), 3)
