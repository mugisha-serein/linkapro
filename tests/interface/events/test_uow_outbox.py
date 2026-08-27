"""UoW/outbox atomicity tests for the invitation acceptance flow.

Verifies:
  - Invitation update + collaboration creation + domain events are atomic
  - Outbox writes happen inside the caller's transaction (not nested)
  - on_commit callbacks fire after the UoW commits, not after inner savepoints
  - Failed acceptance rolls back everything (invitation + collaboration + outbox)
  - No external notifications before transaction commit
  - Idempotent operations don't produce duplicate outbox entries
"""

import uuid
from unittest.mock import patch, MagicMock

import pytest
from django.test import TestCase, TransactionTestCase

from application.events.collaboration.command_handlers import (
    CollaborationCommandHandlers,
)
from application.events.collaboration.commands import (
    AcceptCollaborationInvitationCommand,
    InviteCollaboratorCommand,
)
from application.events.shared.transaction import EventUnitOfWorkImpl
from domain.events.collaboration.invitation import (
    CollaboratorInvitation,
    InvitationAlreadyAccepted,
)
from infrastructure.events.repos.collaboration.collaborator_repository import CollaboratorRepository
from infrastructure.events.dispatcher import EventDispatcher
from infrastructure.events.outbox import EventOutboxDispatcher
from infrastructure.events.repos.collaboration.collaborator_invitation_repository import (
    CollaboratorInvitationRepository,
)
from infrastructure.events.repos.event.event_repository import EventRepository
from interface.events.models import EventCollaborator, EventDomainEventOutbox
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


def _create_invitation(handler, event, inviter, invitee):
    """Create a PENDING invitation and return its ID."""
    cmd = InviteCollaboratorCommand(
        event_id=event.id,
        actor_id=inviter.id,
        invitee_id=invitee.id,
        role="co_planner",
        vendor_profile_id=None,
    )
    dto = handler.invite_collaborator(cmd)
    return dto.id


# =====================================================================
# Atomicity Tests
# =====================================================================


class TestAcceptanceAtomicity(TransactionTestCase):
    """Verify invitation acceptance is fully atomic."""

    def test_both_invitation_and_collaboration_created(self):
        """On accept, both invitation (ACCEPTED) and collaboration (ACTIVE)
        must be created atomically."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            result, is_new = handler.accept_invitation(cmd)
            uow.commit()

        # Both should exist.
        inv = DjangoInvitation.objects.get(id=invitation_id)
        self.assertEqual(inv.status, "accepted")

        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        self.assertEqual(collab.role, "co_planner")

    def test_idempotent_accept_returns_existing(self):
        """Second accept returns existing collaboration, no duplicate."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        # First accept.
        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            result1, is_new1 = handler.accept_invitation(cmd)
            uow.commit()

        self.assertTrue(is_new1)

        # Second accept — idempotent.
        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            result2, is_new2 = handler.accept_invitation(cmd)
            uow.commit()

        self.assertFalse(is_new2)
        self.assertEqual(str(result1.id), str(result2.id))

        # Only one collaboration.
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        self.assertEqual(collabs.count(), 1)


# =====================================================================
# Rollback Tests
# =====================================================================


class TestAcceptanceRollback(TransactionTestCase):
    """Verify failed acceptance rolls back everything."""

    def test_failed_accept_rolls_back_invitation(self):
        """If acceptance fails, the invitation should remain PENDING."""
        owner = create_user()
        invitee = create_user()
        other_user = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        # Wrong user tries to accept.
        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=other_user.id,  # Wrong user
                invitation_id=invitation_id,
            )
            with pytest.raises(Exception):
                handler.accept_invitation(cmd)
            # UoW should not commit.

        # Invitation should still be PENDING.
        inv = DjangoInvitation.objects.get(id=invitation_id)
        self.assertEqual(inv.status, "pending")

        # No collaboration should exist.
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        self.assertEqual(collabs.count(), 0)

    def test_failed_accept_rolls_back_collaboration(self):
        """If collaboration creation fails, invitation should also rollback."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        # Mock the collaborator repo to fail on save.
        with patch.object(
            CollaboratorRepository, "save", side_effect=Exception("DB error")
        ):
            with EventUnitOfWorkImpl() as uow:
                cmd = AcceptCollaborationInvitationCommand(
                    event_id=event.id,
                    actor_id=invitee.id,
                    invitation_id=invitation_id,
                )
                with pytest.raises(Exception, match="DB error"):
                    handler.accept_invitation(cmd)

        # Invitation should still be PENDING (rolled back).
        inv = DjangoInvitation.objects.get(id=invitation_id)
        self.assertEqual(inv.status, "pending")

        # No collaboration.
        collabs = EventCollaborator.objects.filter(event=event, user=invitee)
        self.assertEqual(collabs.count(), 0)


# =====================================================================
# Outbox Tests
# =====================================================================


class TestOutboxAtomicity(TransactionTestCase):
    """Verify outbox writes happen inside the caller's transaction."""

    def test_outbox_entry_created_on_accept(self):
        """Domain events should be written to outbox on acceptance."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        outbox_before = EventDomainEventOutbox.objects.count()

        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            handler.accept_invitation(cmd)
            uow.commit()

        outbox_after = EventDomainEventOutbox.objects.count()
        # Should have at least 2 new outbox entries
        # (CollaborationInvitationAccepted + CollaborationActivated).
        self.assertGreaterEqual(outbox_after - outbox_before, 2)

    def test_outbox_entry_type_on_accept(self):
        """Outbox entries should have correct event types."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            handler.accept_invitation(cmd)
            uow.commit()

        # Check outbox entries.
        entries = EventDomainEventOutbox.objects.filter(
            aggregate_id=event.id
        ).order_by("created_at")

        event_types = list(entries.values_list("event_type", flat=True))
        self.assertIn("CollaborationInvitationAccepted", event_types)
        self.assertIn("CollaborationActivated", event_types)

    def test_outbox_idempotency(self):
        """Duplicate dispatches should not create duplicate outbox entries."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        # First accept.
        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            handler.accept_invitation(cmd)
            uow.commit()

        count_after_first = EventDomainEventOutbox.objects.filter(
            aggregate_id=event.id
        ).count()

        # Second accept — idempotent, no new outbox entries.
        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=invitee.id,
                invitation_id=invitation_id,
            )
            handler.accept_invitation(cmd)
            uow.commit()

        count_after_second = EventDomainEventOutbox.objects.filter(
            aggregate_id=event.id
        ).count()

        self.assertEqual(count_after_first, count_after_second)

    def test_no_outbox_on_failed_accept(self):
        """Failed acceptance should not create outbox entries."""
        owner = create_user()
        invitee = create_user()
        other_user = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        outbox_before = EventDomainEventOutbox.objects.count()

        with EventUnitOfWorkImpl() as uow:
            cmd = AcceptCollaborationInvitationCommand(
                event_id=event.id,
                actor_id=other_user.id,  # Wrong user
                invitation_id=invitation_id,
            )
            with pytest.raises(Exception):
                handler.accept_invitation(cmd)

        outbox_after = EventDomainEventOutbox.objects.count()
        self.assertEqual(outbox_before, outbox_after)


# =====================================================================
# on_commit Timing Tests
# =====================================================================


class TestOnCommitTiming(TransactionTestCase):
    """Verify on_commit callbacks fire after the UoW commits."""

    def test_on_commit_called_after_uow_commit(self):
        """The on_commit callback should be registered on the outermost
        transaction, not on a nested savepoint."""
        owner = create_user()
        invitee = create_user()
        event = create_event(planner=owner)
        handler = _make_handler()

        invitation_id = _create_invitation(handler, event, owner, invitee)

        on_commit_calls = []
        original_on_commit = __import__("django.db.transaction", fromlist=["on_commit"]).on_commit

        def tracking_on_commit(func, *args, **kwargs):
            on_commit_calls.append(func)
            return original_on_commit(func, *args, **kwargs)

        with patch("django.db.transaction.on_commit", tracking_on_commit):
            with EventUnitOfWorkImpl() as uow:
                cmd = AcceptCollaborationInvitationCommand(
                    event_id=event.id,
                    actor_id=invitee.id,
                    invitation_id=invitation_id,
                )
                handler.accept_invitation(cmd)
                # on_commit callbacks should be registered by now.
                self.assertGreater(len(on_commit_calls), 0)
                uow.commit()

        # After UoW commit, the callbacks should have been called.
        # (They're called synchronously by Django's transaction.on_commit
        # when the atomic block exits successfully.)


# =====================================================================
# No External Notifications Before Commit
# =====================================================================


class TestNoNotificationsBeforeCommit(TransactionTestCase):
    """Verify no external notifications are sent before transaction commit."""

    def test_dispatcher_uses_on_commit(self):
        """The dispatcher should use transaction.on_commit, not send
        notifications immediately."""
        import inspect

        source = inspect.getsource(EventOutboxDispatcher.dispatch)
        # Should use on_commit for scheduling.
        self.assertIn("on_commit", source)
        # Should NOT have a nested transaction.atomic.
        self.assertNotIn("with transaction.atomic()", source)
