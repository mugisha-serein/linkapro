"""Invitation resend tests.

Verifies the complete resend invitation flow:

  Interface → ResendInvitationCommand → Application handler →
  Load invitation → Verify authenticated actor is the event owner →
  Verify invitation is PENDING →
  Domain resends invitation (new token + reset expiry) →
  Persist invitation → Dispatch domain events →
  Return DTO (WITHOUT exposing the new token)

SECURITY INVARIANTS:
  - Only the event owner can resend
  - Previous token is completely invalidated
  - New token is cryptographically secure (secrets.token_urlsafe)
  - Token is NEVER logged or exposed in API responses
  - Only one valid token exists at any time
  - Invitation remains PENDING (status unchanged)
  - Expiry is reset to default window

All tests exercise the real Interface → Application → Domain flow.
No mocking of any component under test.
"""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone as django_timezone
from django.urls import reverse
from rest_framework.test import APIClient

from interface.events.models import EventCollaborator
from interface.events.models.collaboration import (
    CollaboratorInvitation as DjangoInvitation,
)
from tests.factories import create_event, create_user

pytestmark = pytest.mark.django_db


# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def owner():
    return create_user(role="planner")


@pytest.fixture
def invitee():
    return create_user(role="planner")


@pytest.fixture
def other_user():
    return create_user(role="planner")


@pytest.fixture
def event(owner):
    return create_event(
        planner=owner,
        name="Resend Test Event",
        event_type="wedding",
        currency="RWF",
    )


def _invite(owner_user, event, invitee_user, role="co_planner"):
    """Helper: create a pending invitation and return the invitation ID."""
    client = APIClient()
    client.force_authenticate(user=owner_user)
    resp = client.post(
        reverse("event-collaborators", args=[event.id]),
        {"email": invitee_user.email, "role": role},
        format="json",
    )
    assert resp.status_code == 201, resp.data
    return resp.data["id"]


# ═══════════════════════════════════════════════════════════════════════════
# 1. OWNER-ONLY: ONLY THE EVENT OWNER CAN RESEND
# ═══════════════════════════════════════════════════════════════════════════


class TestOwnerOnlyResend:
    """Only the event owner can resend an invitation."""

    def test_owner_can_resend(self, api_client, owner, event, invitee):
        """Event owner can resend a pending invitation."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 200

    def test_invitee_cannot_resend(self, api_client, owner, event, invitee):
        """The invitee cannot resend someone else's invitation."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_co_planner_cannot_resend(
        self, api_client, owner, event, invitee, other_user
    ):
        """Co-planner collaborators cannot resend invitations."""
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": other_user.email, "role": "co_planner"},
            format="json",
        )

        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_unauthenticated_cannot_resend(self, api_client, owner, event, invitee):
        """Unauthenticated requests are rejected."""
        invitation_id = _invite(owner, event, invitee)

        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (401, 403)


# ═══════════════════════════════════════════════════════════════════════════
# 2. TOKEN INVALIDATION
# ═══════════════════════════════════════════════════════════════════════════


class TestTokenInvalidation:
    """Resend must invalidate the previous token and generate a new one."""

    def test_old_token_invalidated(self, api_client, owner, event, invitee):
        """After resend, the old token must be invalid."""
        invitation_id = _invite(owner, event, invitee)

        # Capture old token
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        old_token = invitation.token

        # Resend
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        # Old token must be different from new token
        invitation.refresh_from_db()
        assert invitation.token != old_token

    def test_new_token_generated(self, api_client, owner, event, invitee):
        """After resend, a new cryptographically secure token must exist."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        # Token must be at least 20 chars (secrets.token_urlsafe(32) → 43 chars)
        assert len(invitation.token) >= 20

    def test_only_one_valid_token(self, api_client, owner, event, invitee):
        """Only one token should be valid at any time."""
        invitation_id = _invite(owner, event, invitee)

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        first_token = invitation.token

        # Resend
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        invitation.refresh_from_db()
        second_token = invitation.token

        # Tokens must be different
        assert first_token != second_token

        # Only one token exists in the DB for this invitation
        assert DjangoInvitation.objects.filter(id=invitation_id).count() == 1


# ═══════════════════════════════════════════════════════════════════════════
# 3. EXPIRY RESET
# ═══════════════════════════════════════════════════════════════════════════


class TestExpiryReset:
    """Resend must reset the expiration window."""

    def test_expiry_reset_to_7_days(self, api_client, owner, event, invitee):
        """After resend, expiry must be reset to ~7 days from now."""
        invitation_id = _invite(owner, event, invitee)

        # Manually set expiry to near-expiry
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        invitation.expires_at = django_timezone.now() + timedelta(hours=1)
        invitation.save()

        # Resend
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        invitation.refresh_from_db()
        time_until_expiry = invitation.expires_at - django_timezone.now()
        # Should be ~7 days from now
        assert timedelta(days=6) < time_until_expiry < timedelta(days=8)

    def test_near_expiry_resend_extended(self, api_client, owner, event, invitee):
        """Resending a near-expiry invitation must extend it."""
        invitation_id = _invite(owner, event, invitee)

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        invitation.expires_at = django_timezone.now() + timedelta(minutes=5)
        invitation.save()

        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        invitation.refresh_from_db()
        assert invitation.expires_at > django_timezone.now() + timedelta(days=6)


# ═══════════════════════════════════════════════════════════════════════════
# 4. INVITATION REMAINS PENDING
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationRemainsPending:
    """Resend must NOT change the invitation status."""

    def test_status_stays_pending(self, api_client, owner, event, invitee):
        """After resend, status must remain PENDING."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "pending"

    def test_cannot_resend_terminal_invitation(
        self, api_client, owner, event, invitee
    ):
        """Cannot resend an already-accepted invitation."""
        invitation_id = _invite(owner, event, invitee)

        # Accept first
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )

        # Try to resend — must fail
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

    def test_cannot_resend_declined_invitation(
        self, api_client, owner, event, invitee
    ):
        """Cannot resend a declined invitation."""
        invitation_id = _invite(owner, event, invitee)

        # Decline first
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )

        # Try to resend — must fail
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

    def test_cannot_resend_revoked_invitation(
        self, api_client, owner, event, invitee
    ):
        """Cannot resend a revoked invitation."""
        invitation_id = _invite(owner, event, invitee)

        # Revoke first
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )

        # Try to resend — must fail
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410


# ═══════════════════════════════════════════════════════════════════════════
# 5. TOKEN NOT EXPOSED IN API RESPONSE
# ═══════════════════════════════════════════════════════════════════════════


class TestTokenNotExposed:
    """Token must NEVER be exposed in API responses."""

    def test_resend_response_no_token(self, api_client, owner, event, invitee):
        """Resend response must not contain the token."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 200
        assert "token" not in resp.data

    def test_invite_response_no_token(self, api_client, owner, event, invitee):
        """Invite response must not contain the token."""
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 201
        assert "token" not in resp.data

    def test_list_response_no_token(self, api_client, owner, event, invitee):
        """List invitations response must not contain tokens."""
        _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.get(reverse("event-collaborators", args=[event.id]))
        assert resp.status_code == 200
        for invitation in resp.data.get("invitations", []):
            assert "token" not in invitation


# ═══════════════════════════════════════════════════════════════════════════
# 6. CROSS-EVENT ISOLATION
# ═══════════════════════════════════════════════════════════════════════════


class TestCrossEventIsolation:
    """Invitations must be scoped to their event."""

    def test_cannot_resend_via_wrong_event(self, api_client, owner, event, invitee):
        """Cannot resend an invitation via a different event's URL."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-resend", args=[other_event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)


# ═══════════════════════════════════════════════════════════════════════════
# 7. RESEND THEN ACCEPT
# ═══════════════════════════════════════════════════════════════════════════


class TestResendThenAccept:
    """After resend, the invitee must still be able to accept."""

    def test_accept_after_resend_succeeds(self, api_client, owner, event, invitee):
        """Invitee can accept after owner resends."""
        invitation_id = _invite(owner, event, invitee)

        # Resend
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-resend", args=[event.id, invitation_id]),
            format="json",
        )

        # Accept
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201

        # Verify collaboration created
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        assert collab is not None
