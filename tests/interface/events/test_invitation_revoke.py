"""Revoke invitation tests.

Verifies the complete revoke invitation flow:

  Interface → CancelCollaborationInvitationCommand → Application handler →
  Load invitation → Verify authenticated actor is the event owner →
  Verify invitation is PENDING → Verify not expired →
  Domain revokes invitation (PENDING → REVOKED) →
  Persist invitation → Dispatch domain events

CRITICAL INVARIANTS:
  - Only the event owner can revoke
  - No collaboration is created or modified
  - A revoked invitation cannot later be accepted
  - REVOKED is a terminal state — no further transitions allowed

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
        name="Revoke Test Event",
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
# 1. OWNER-ONLY: ONLY THE EVENT OWNER CAN REVOKE
# ═══════════════════════════════════════════════════════════════════════════


class TestOwnerOnlyRevoke:
    """Only the event owner can revoke an invitation."""

    def test_owner_can_revoke(self, api_client, owner, event, invitee):
        """Event owner can revoke a pending invitation."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        # Verify invitation is REVOKED
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "revoked"
        assert invitation.revoked_at is not None

    def test_invitee_cannot_revoke(self, api_client, owner, event, invitee):
        """The invitee cannot revoke someone else's invitation."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

        # Invitation should still be PENDING
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "pending"

    def test_co_planner_cannot_revoke(
        self, api_client, owner, event, invitee, other_user
    ):
        """Co-planner collaborators cannot revoke invitations."""
        # Make other_user a co-planner
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": other_user.email, "role": "co_planner"},
            format="json",
        )

        invitation_id = _invite(owner, event, invitee)

        # Co-planner tries to revoke — should fail
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_unrelated_user_cannot_revoke(self, api_client, owner, event, invitee):
        """A user with no relationship to the event cannot revoke."""
        invitation_id = _invite(owner, event, invitee)
        other = create_user(role="planner")

        api_client.force_authenticate(user=other)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_unauthenticated_cannot_revoke(self, api_client, owner, event, invitee):
        """Unauthenticated requests are rejected."""
        invitation_id = _invite(owner, event, invitee)

        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (401, 403)


# ═══════════════════════════════════════════════════════════════════════════
# 2. PENDING → REVOKED TRANSITION
# ═══════════════════════════════════════════════════════════════════════════


class TestPendingToRevokedTransition:
    """PENDING → REVOKED is the only valid transition for revoke."""

    def test_pending_to_revoked_succeeds(self, api_client, owner, event, invitee):
        """PENDING → REVOKED must succeed."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "revoked"
        assert invitation.revoked_at is not None

    def test_already_revoked_rejected(self, api_client, owner, event, invitee):
        """REVOKED → REVOKED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)

        # First revoke — succeeds
        resp1 = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp1.status_code == 204

        # Second revoke — must fail
        resp2 = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp2.status_code == 410

    def test_already_accepted_rejected(self, api_client, owner, event, invitee):
        """ACCEPTED → REVOKED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        # Accept first
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )

        # Owner tries to revoke — must fail
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

    def test_already_declined_rejected(self, api_client, owner, event, invitee):
        """DECLINED → REVOKED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        # Invitee declines first
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )

        # Owner tries to revoke — must fail
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

    def test_expired_rejected(self, api_client, owner, event, invitee):
        """EXPIRED → REVOKED must be rejected (terminal state)."""
        invitation_id = _invite(owner, event, invitee)

        # Manually expire the invitation
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        invitation.expires_at = django_timezone.now() - timedelta(hours=1)
        invitation.save()

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410


# ═══════════════════════════════════════════════════════════════════════════
# 3. REVOKED INVITATION CANNOT BE ACCEPTED
# ═══════════════════════════════════════════════════════════════════════════


class TestRevokedCannotBeAccepted:
    """A revoked invitation cannot later be accepted."""

    def test_invitee_cannot_accept_revoked(self, api_client, owner, event, invitee):
        """Invitee cannot accept a revoked invitation."""
        invitation_id = _invite(owner, event, invitee)

        # Owner revokes
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee tries to accept — must fail
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 409

        # No collaboration should be created
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        assert collabs.count() == 0

    def test_invitee_cannot_decline_revoked(self, api_client, owner, event, invitee):
        """Invitee cannot decline a revoked invitation."""
        invitation_id = _invite(owner, event, invitee)

        # Owner revokes
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee tries to decline — must fail
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

    def test_revoked_grants_no_event_access(
        self, api_client, owner, event, invitee
    ):
        """A revoked invitation does NOT grant event access."""
        invitation_id = _invite(owner, event, invitee)

        # Owner revokes
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee should NOT have access
        api_client.force_authenticate(user=invitee)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════
# 4. NO COLLABORATION CREATED
# ═══════════════════════════════════════════════════════════════════════════


class TestNoCollaborationCreated:
    """Revoking must NOT create any collaboration."""

    def test_revoke_does_not_create_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Revoking an invitation must not create a collaboration."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        # No collaboration should exist
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee
        )
        assert collabs.count() == 0

    def test_revoke_returns_no_body(self, api_client, owner, event, invitee):
        """Revoke should return 204 with no body."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204
        assert resp.content == b"" or resp.content is None


# ═══════════════════════════════════════════════════════════════════════════
# 5. INVITEE CANNOT ACCEPT AFTER REVOKE
# ═══════════════════════════════════════════════════════════════════════════


class TestInviteeCannotAcceptAfterRevoke:
    """The invitee must not be able to accept after the owner revokes."""

    def test_revoke_then_accept_rejected(self, api_client, owner, event, invitee):
        """Owner revokes, then invitee tries to accept — must fail."""
        invitation_id = _invite(owner, event, invitee)

        # Owner revokes
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee tries to accept — must fail
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 409

        # Invitation should still be REVOKED
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "revoked"

    def test_revoke_then_decline_rejected(self, api_client, owner, event, invitee):
        """Owner revokes, then invitee tries to decline — must fail."""
        invitation_id = _invite(owner, event, invitee)

        # Owner revokes
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )

        # Invitee tries to decline — must fail
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410


# ═══════════════════════════════════════════════════════════════════════════
# 6. CROSS-EVENT ISOLATION
# ═══════════════════════════════════════════════════════════════════════════


class TestCrossEventIsolation:
    """Invitations must be scoped to their event."""

    def test_cannot_revoke_via_wrong_event(self, api_client, owner, event, invitee):
        """Cannot revoke an invitation via a different event's URL."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[other_event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

        # Invitation should still be PENDING on the original event
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "pending"


# ═══════════════════════════════════════════════════════════════════════════
# 7. VENDOR ROLE INVITATION
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorRoleRevoke:
    """Vendor-role invitations can also be revoked."""

    def test_owner_can_revoke_vendor_invitation(self, api_client, owner, event):
        """Owner can revoke a vendor-role invitation."""
        from tests.factories import create_vendor_profile

        vendor_user = create_user(role="planner")
        vendor_profile = create_vendor_profile(user=vendor_user)

        # Create vendor invitation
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

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "revoked"
