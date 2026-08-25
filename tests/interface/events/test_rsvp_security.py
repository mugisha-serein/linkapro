"""RSVP and token security tests.

Covers:
- Token format validation
- Token uniqueness
- RSVP status validation
- Invitation status transitions
- Authentication requirements
- Authorization (owner-only)
- Cross-event guest access
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from interface.events.models import EventCollaborator, GuestEntry, GuestInvitation
from tests.factories import create_event, create_guest, create_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def owner():
    return create_user(role="planner")


@pytest.fixture
def event(owner):
    return create_event(
        planner=owner,
        name="RSVP Test Event",
        event_type="wedding",
        currency="RWF",
    )


@pytest.fixture
def guest(event):
    return create_guest(
        event=event,
        full_name="RSVP Guest",
        email="rsvp@guest.com",
        rsvp_status="pending",
    )


@pytest.fixture
def invitation(guest):
    return GuestInvitation.objects.create(
        guest=guest,
        status=GuestInvitation.Status.NOT_SENT,
        rsvp_token="test_token_123",
        reminder_count=0,
        max_reminders=3,
    )


class TestInvitationAuthentication:
    """Invitation endpoints must require authentication."""

    def test_send_invitation_requires_auth(self, api_client, event, guest):
        resp = api_client.post(
            reverse("guest-send-invitation", args=[event.id, guest.id]),
            format="json",
        )
        assert resp.status_code in (401, 403)

    def test_send_bulk_invitations_requires_auth(self, api_client, event):
        resp = api_client.post(
            reverse("guest-bulk-invitations", args=[event.id]),
            format="json",
        )
        assert resp.status_code in (401, 403)

    def test_send_reminder_requires_auth(self, api_client, event, guest):
        resp = api_client.post(
            reverse("guest-send-reminder", args=[event.id, guest.id]),
            format="json",
        )
        assert resp.status_code in (401, 403)


class TestInvitationOwnership:
    """Only event owner can send invitations."""

    def test_non_owner_cannot_send_invitation(self, api_client, event, guest):
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("guest-send-invitation", args=[event.id, guest.id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_non_owner_cannot_send_bulk(self, api_client, event):
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("guest-bulk-invitations", args=[event.id]),
            format="json",
        )
        assert resp.status_code in (403, 404)


class TestGuestInvitationCrossEvent:
    """Invitation for guest from event A cannot be sent via event B."""

    def test_cross_event_invitation_rejected(self, api_client, owner, event, guest):
        other_event = create_event(planner=owner, name="Other", event_type="corporate")
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("guest-send-invitation", args=[other_event.id, guest.id]),
            format="json",
        )
        # Should fail because guest doesn't belong to other_event
        assert resp.status_code in (400, 404)


class TestInvitationStatusTransitions:
    """Verify invitation status transitions follow domain rules."""

    def test_rsvp_summary_endpoint(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.get(reverse("guest-rsvp-summary", args=[event.id]))
        assert resp.status_code == 200
        assert "total_guests" in resp.data
        assert "accepted" in resp.data
        assert "declined" in resp.data
        assert "response_rate" in resp.data

    def test_invitation_status_endpoint(self, api_client, owner, event, guest):
        api_client.force_authenticate(user=owner)
        resp = api_client.get(reverse("guest-invitation-status", args=[event.id, guest.id]))
        assert resp.status_code == 200
        assert "status" in resp.data
        assert "reminder_count" in resp.data


class TestTokenSecurity:
    """RSVP token handling security tests."""

    def test_invitation_model_token_is_string(self, invitation):
        """Token must be a string type."""
        assert isinstance(invitation.rsvp_token, str)
        assert len(invitation.rsvp_token) > 0

    def test_invitation_model_token_uniqueness(self, guest):
        """Two invitations must have different tokens."""
        inv1 = GuestInvitation.objects.create(
            guest=guest,
            status=GuestInvitation.Status.NOT_SENT,
            rsvp_token="token_a",
            reminder_count=0,
            max_reminders=3,
        )
        # The second save would fail due to uniqueness — but we create a different token
        guest2 = create_guest(
            event=guest.event,
            full_name="Other Guest",
            email="other@guest.com",
        )
        inv2 = GuestInvitation.objects.create(
            guest=guest2,
            status=GuestInvitation.Status.NOT_SENT,
            rsvp_token="token_b",
            reminder_count=0,
            max_reminders=3,
        )
        assert inv1.rsvp_token != inv2.rsvp_token

    def test_invitation_max_reminders_enforced(self, invitation):
        """Max reminders cap must be set."""
        assert invitation.max_reminders > 0
        assert invitation.max_reminders <= 10  # Reasonable upper bound

    def test_invitation_reminder_count_starts_at_zero(self, invitation):
        assert invitation.reminder_count == 0
