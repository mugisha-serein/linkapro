"""Decline invitation tests.

Verifies the complete decline invitation flow:

  Interface → DeclineInvitationCommand → Application handler →
  Load invitation → Verify authenticated actor is the intended invitee →
  Verify invitation is PENDING → Verify not expired/revoked →
  Domain declines invitation (PENDING → DECLINED) →
  Persist invitation → Dispatch domain events

CRITICAL INVARIANTS:
  - Only the intended invitee can decline
  - No collaboration is created or modified
  - Declining an invitation does NOT grant event access
  - DECLINED is a terminal state — no further transitions allowed

All tests exercise the real Interface → Application → Domain flow.
No mocking of any component under test.
"""

import uuid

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
        name="Decline Test Event",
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
# 1. INVITEE-ONLY: ONLY THE INTENDED INVITEE CAN DECLINE
# ═══════════════════════════════════════════════════════════════════════════


class TestInviteeOnlyDecline:
    """Only the intended invitee can decline their own invitation."""

    def test_invitee_can_decline(self, api_client, owner, event, invitee):
        """The intended invitee can decline their own invitation."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        # Verify invitation is DECLINED
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "declined"
        assert invitation.declined_at is not None

    def test_other_user_cannot_decline(self, api_client, owner, event, invitee, other_user):
        """A different user cannot decline someone else's invitation."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

        # Invitation should still be PENDING
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "pending"

    def test_owner_cannot_decline_invitee_invitation(
        self, api_client, owner, event, invitee
    ):
        """The event owner cannot decline an invitation sent to someone else."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_cannot_decline(self, api_client, owner, event, invitee):
        """Unauthenticated requests are rejected."""
        invitation_id = _invite(owner, event, invitee)

        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (401, 403)


# ═══════════════════════════════════════════════════════════════════════════
# 2. NO COLLABORATION CREATED
# ═══════════════════════════════════════════════════════════════════════════


class TestNoCollaborationCreated:
    """Declining must NOT create any collaboration."""

    def test_decline_does_not_create_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Declining an invitation must not create a collaboration."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        # No collaboration should exist
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee
        )
        assert collabs.count() == 0

    def test_decline_returns_no_body(self, api_client, owner, event, invitee):
        """Decline should return 204 with no body (no collaboration DTO)."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204
        assert resp.content == b"" or resp.content is None


# ═══════════════════════════════════════════════════════════════════════════
# 3. NO EVENT ACCESS GRANTED
# ═══════════════════════════════════════════════════════════════════════════


class TestNoEventAccessGranted:
    """Declining must NOT grant event access."""

    def test_declined_invitee_cannot_access_event(
        self, api_client, owner, event, invitee
    ):
        """After declining, the invitee must NOT have event access."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee should NOT have access to the event
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_declined_invitee_cannot_list_collaborators(
        self, api_client, owner, event, invitee
    ):
        """After declining, the invitee must NOT see collaborators."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee should NOT see collaborators
        resp = api_client.get(reverse("event-collaborators", args=[event.id]))
        assert resp.status_code in (403, 404)

    def test_declined_invitee_cannot_access_sub_resources(
        self, api_client, owner, event, invitee
    ):
        """After declining, the invitee must NOT access sub-resources."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee should NOT see guests, budget, etc.
        resp = api_client.get(reverse("event-guests", args=[event.id]))
        assert resp.status_code in (403, 404)

        resp = api_client.get(reverse("event-budget-lines", args=[event.id]))
        assert resp.status_code in (403, 404)


# ═══════════════════════════════════════════════════════════════════════════
# 4. PENDING → DECLINED TRANSITION
# ═══════════════════════════════════════════════════════════════════════════


class TestPendingToDeclinedTransition:
    """PENDING → DECLINED is the only valid transition for decline."""

    def test_pending_to_declined_succeeds(self, api_client, owner, event, invitee):
        """PENDING → DECLINED must succeed."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "declined"
        assert invitation.declined_at is not None

    def test_already_declined_rejected(self, api_client, owner, event, invitee):
        """DECLINED → DECLINED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)

        # First decline — succeeds
        resp1 = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp1.status_code == 204

        # Second decline — must fail
        resp2 = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp2.status_code == 409

    def test_already_accepted_rejected(self, api_client, owner, event, invitee):
        """ACCEPTED → DECLINED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)

        # Accept first
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )

        # Then try to decline — must fail
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 409

    def test_expired_rejected(self, api_client, owner, event, invitee):
        """EXPIRED → DECLINED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        # Manually expire the invitation
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        invitation.expires_at = django_timezone.now() - __import__("datetime").timedelta(hours=1)
        invitation.save()

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410


# ═══════════════════════════════════════════════════════════════════════════
# 5. INVITATION STATE → ACCESS GRANTS
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationStateAccessGrants:
    """Only ACCEPTED invitations grant event access."""

    def test_pending_grants_no_access(self, api_client, owner, event, invitee):
        """PENDING invitation does NOT grant event access."""
        _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_declined_grants_no_access(self, api_client, owner, event, invitee):
        """DECLINED invitation does NOT grant event access."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )

        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_accepted_grants_access(self, api_client, owner, event, invitee):
        """ACCEPTED invitation DOES grant event access."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )

        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════
# 6. CROSS-EVENT ISOLATION
# ═══════════════════════════════════════════════════════════════════════════


class TestCrossEventIsolation:
    """Invitations must be scoped to their event."""

    def test_cannot_decline_via_wrong_event(self, api_client, owner, event, invitee):
        """Cannot decline an invitation via a different event's URL."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[other_event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

        # Invitation should still be PENDING on the original event
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "pending"


# ═══════════════════════════════════════════════════════════════════════════
# 7. VENDOR ROLE INVITATION
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorRoleDecline:
    """Vendor-role invitations can also be declined."""

    def test_vendor_invitee_can_decline(self, api_client, owner, event):
        """A vendor-role invitee can decline their invitation."""
        from tests.factories import create_vendor_profile

        vendor_user = create_user(role="planner")
        vendor_profile = create_vendor_profile(user=vendor_user)

        # Create invitation with vendor_profile_id
        client = APIClient()
        client.force_authenticate(user=owner)
        resp = client.post(
            reverse("event-collaborators", args=[event.id]),
            {
                "email": vendor_user.email,
                "role": "vendor",
                "vendor_profile_id": str(vendor_profile.id),
            },
            format="json",
        )
        assert resp.status_code == 201, resp.data
        invitation_id = resp.data["id"]

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "declined"
