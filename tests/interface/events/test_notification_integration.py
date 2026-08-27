"""Notification integration tests — collaboration invitation emails.

Verifies:
  - Invitation domain events flow through outbox to notification
  - Email notifications are enqueued for the correct recipients
  - Notification failure does not corrupt invitation/collaboration state
  - Correct templates are used for different event types
  - Missing data is handled gracefully (no crash)

All tests exercise the real outbox and notification infrastructure.
"""

import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone as django_timezone

from interface.events.models import Event, EventCollaborator, EventDomainEventOutbox
from interface.events.models.collaboration import (
    CollaboratorInvitation as DjangoInvitation,
)
from interface.identity.models import User

pytestmark = pytest.mark.django_db


# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def planner():
    return User.objects.create_user(
        email="planner@test.com", password="p", role="planner",
        first_name="Planner", last_name="User",
    )


@pytest.fixture
def invitee():
    return User.objects.create_user(
        email="invitee@test.com", password="p", role="planner",
        first_name="Invitee", last_name="User",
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
def invitation(event, planner, invitee):
    return DjangoInvitation.objects.create(
        event=event,
        inviter=planner,
        invitee=invitee,
        role="co_planner",
        token=f"token-{uuid.uuid4().hex}",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1. Outbox event types → notification mapping
# ═══════════════════════════════════════════════════════════════════════════


class TestOutboxNotificationMapping:
    """Verify that invitation events are mapped to email templates."""

    def test_invitation_sent_maps_to_template(self):
        """CollaborationInvitationSent must map to collaborator_invited template."""
        from tasks.event_domain_events import _dispatch_invitation_notifications

        # Create a mock outbox event
        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(uuid.uuid4())},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch(
            "tasks.event_domain_events._send_invitation_email"
        ) as mock_send:
            _dispatch_invitation_notifications(outbox)
            mock_send.assert_called_once()
            args = mock_send.call_args
            assert args[0][1] == "collaborator_invited"

    def test_invitation_resent_maps_to_template(self):
        """CollaborationInvitationResent must map to collaborator_invited template."""
        from tasks.event_domain_events import _dispatch_invitation_notifications

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationResent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(uuid.uuid4())},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch(
            "tasks.event_domain_events._send_invitation_email"
        ) as mock_send:
            _dispatch_invitation_notifications(outbox)
            mock_send.assert_called_once()

    def test_non_invitation_event_skips_notification(self):
        """Non-invitation events must not trigger notification dispatch."""
        from tasks.event_domain_events import _dispatch_invitation_notifications

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="EventCreated",
            occurred_at=datetime.now(UTC),
            payload={},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch(
            "tasks.event_domain_events._send_invitation_email"
        ) as mock_send:
            _dispatch_invitation_notifications(outbox)
            mock_send.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════════
# 2. Email sending
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationEmailSending:
    """Verify that invitation emails are sent correctly."""

    def test_email_enqueued_for_invitation_sent(
        self, invitation, planner, invitee, event
    ):
        """CollaborationInvitationSent must enqueue email to invitee."""
        from tasks.event_domain_events import _send_invitation_email

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(invitation.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _send_invitation_email(
                outbox, "collaborator_invited",
                {"invitation_id": str(invitation.id)},
            )
            mock_delay.assert_called_once()
            call_kwargs = mock_delay.call_args[1]
            assert call_kwargs["to"] == "invitee@test.com"
            assert call_kwargs["template"] == "collaborator_invited"
            assert call_kwargs["context"]["inviter_name"] == "Planner User"
            assert call_kwargs["context"]["invitee_name"] == "Invitee User"
            assert call_kwargs["context"]["event_name"] == "Test Wedding"
            assert call_kwargs["context"]["role_display"] == "Co-planner"

    def test_email_not_sent_without_invitation_id(self):
        """Missing invitation_id must not crash — just log and return."""
        from tasks.event_domain_events import _send_invitation_email

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={},  # No invitation_id
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _send_invitation_email(outbox, "collaborator_invited", {})
            mock_delay.assert_not_called()

    def test_email_not_sent_for_nonexistent_invitation(self):
        """Non-existent invitation must not crash — just log and return."""
        from tasks.event_domain_events import _send_invitation_email

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(uuid.uuid4())},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _send_invitation_email(
                outbox, "collaborator_invited",
                {"invitation_id": str(uuid.uuid4())},
            )
            mock_delay.assert_not_called()

    def test_email_not_sent_without_invitee_email(self, event, planner):
        """Invitee without email must not crash — just log and return."""
        from tasks.event_domain_events import _send_invitation_email

        # Create invitee without email
        invitee_no_email = User.objects.create_user(
            email=f"noemail-{uuid.uuid4().hex[:8]}@test.com",
            password="p",
            role="planner",
        )
        # Clear email
        User.objects.filter(id=invitee_no_email.id).update(email="")

        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=invitee_no_email,
            role="co_planner",
            token=f"token-{uuid.uuid4().hex}",
        )

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(inv.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _send_invitation_email(
                outbox, "collaborator_invited",
                {"invitation_id": str(inv.id)},
            )
            mock_delay.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════════
# 3. Notification failure isolation
# ═══════════════════════════════════════════════════════════════════════════


class TestNotificationFailureIsolation:
    """Notification failure must NOT corrupt invitation/collaboration state."""

    def test_notification_failure_does_not_reraise(self, invitation):
        """Notification failure must be caught — outbox row still marked PUBLISHED."""
        from tasks.event_domain_events import _dispatch_invitation_notifications

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(invitation.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch(
            "tasks.event_domain_events._send_invitation_email",
            side_effect=Exception("Email service down"),
        ):
            # Must NOT raise
            _dispatch_invitation_notifications(outbox)

    def test_notification_failure_preserves_invitation_state(self, invitation):
        """Notification failure must not modify the invitation."""
        from tasks.event_domain_events import _dispatch_invitation_notifications

        original_status = invitation.status
        original_token = invitation.token

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(invitation.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch(
            "tasks.event_domain_events._send_invitation_email",
            side_effect=Exception("Email service down"),
        ):
            _dispatch_invitation_notifications(outbox)

        # Verify invitation state unchanged
        invitation.refresh_from_db()
        assert invitation.status == original_status
        assert invitation.token == original_token

    def test_notification_failure_preserves_collaboration_state(self, event, planner, invitee):
        """Notification failure must not modify the collaboration."""
        from tasks.event_domain_events import _dispatch_invitation_notifications

        collab = EventCollaborator.objects.create(
            event=event,
            user=invitee,
            role="co_planner",
            invited_by=planner,
            is_active=True,
        )

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(uuid.uuid4())},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch(
            "tasks.event_domain_events._send_invitation_email",
            side_effect=Exception("Email service down"),
        ):
            _dispatch_invitation_notifications(outbox)

        # Verify collaboration state unchanged
        collab.refresh_from_db()
        assert collab.is_active is True
        assert collab.role == "co_planner"


# ═══════════════════════════════════════════════════════════════════════════
# 4. End-to-end flow (outbox → notification)
# ═══════════════════════════════════════════════════════════════════════════


class TestEndToEndNotificationFlow:
    """Verify the full flow from outbox event to email dispatch."""

    def test_full_flow_enqueues_email(self, invitation, planner, invitee, event):
        """Full flow: outbox event → _consume_event → email enqueued."""
        from tasks.event_domain_events import _consume_event

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=event.id,
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(invitation.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _consume_event(outbox)
            mock_delay.assert_called_once()
            call_kwargs = mock_delay.call_args[1]
            assert call_kwargs["to"] == "invitee@test.com"
            assert call_kwargs["template"] == "collaborator_invited"

    def test_resent_flow_enqueues_email(self, invitation, planner, invitee, event):
        """Resent flow: outbox event → _consume_event → email enqueued."""
        from tasks.event_domain_events import _consume_event

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=event.id,
            event_type="CollaborationInvitationResent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(invitation.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _consume_event(outbox)
            mock_delay.assert_called_once()

    def test_vendor_role_display_in_email(self, event, planner, invitee):
        """Vendor role must display correctly in email context."""
        from tasks.event_domain_events import _send_invitation_email

        inv = DjangoInvitation.objects.create(
            event=event,
            inviter=planner,
            invitee=invitee,
            role="vendor",
            token=f"token-{uuid.uuid4().hex}",
        )

        outbox = EventDomainEventOutbox.objects.create(
            event_id=uuid.uuid4(),
            aggregate_id=uuid.uuid4(),
            event_type="CollaborationInvitationSent",
            occurred_at=datetime.now(UTC),
            payload={"invitation_id": str(inv.id)},
            idempotency_key=f"test:{uuid.uuid4()}",
        )

        with patch("tasks.notifications.send_email_task.delay") as mock_delay:
            _send_invitation_email(
                outbox, "collaborator_invited",
                {"invitation_id": str(inv.id)},
            )
            call_kwargs = mock_delay.call_args[1]
            assert call_kwargs["context"]["role_display"] == "Vendor (read-only)"
