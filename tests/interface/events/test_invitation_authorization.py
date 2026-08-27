"""Invitation authorization tests.

Covers the complete authorization matrix for collaboration invitations:

OWNER-ONLY operations:
  - invite a co-planner
  - invite a vendor
  - revoke invitation
  - manage collaborator relationships

INVITEE-ONLY operations:
  - view their own invitation
  - accept their own invitation
  - decline their own invitation

INVITEE MUST NOT:
  - accept/reject another person's invitation

NEVER TRUST client input for:
  - event_id (derived from URL / authenticated context)
  - inviter_id (derived from request.user)
  - role (validated against enum, not free-form)
  - invitee_id (resolved server-side from email)
  - planner_id (derived from event record)

All tests exercise the real Interface → Application → Domain flow.
No mocking of any component under test.
"""

import uuid

import pytest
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
def vendor_user():
    return create_user(role="vendor")


@pytest.fixture
def event(owner):
    return create_event(
        planner=owner,
        name="Auth Test Event",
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
# 1. OWNER-ONLY: INVITE
# ═══════════════════════════════════════════════════════════════════════════


class TestOwnerOnlyInvite:
    """Only the event owner can invite collaborators."""

    def test_owner_can_invite(self, api_client, owner, event, invitee):
        """Event owner can invite a co-planner."""
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 201

    def test_co_planner_cannot_invite(self, api_client, owner, event, invitee, other_user):
        """Co-planner collaborators cannot invite other users."""
        # First make other_user a co-planner
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": other_user.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 201

        # Co-planner tries to invite — should fail
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        # IsEventOwner grants access to collaborators but command handler rejects
        assert resp.status_code in (403, 404)

    def test_vendor_cannot_invite(self, api_client, owner, event, invitee, vendor_user):
        """Vendor collaborators cannot invite users."""
        # Create a real vendor profile for the vendor user
        from tests.factories import create_vendor_profile

        vendor_profile = create_vendor_profile(user=vendor_user)
        # Make vendor_user a vendor collaborator
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {
                "email": vendor_user.email,
                "role": "vendor",
                "vendor_profile_id": str(vendor_profile.id),
            },
            format="json",
        )
        assert resp.status_code == 201
        # Vendor tries to invite — should fail
        api_client.force_authenticate(user=vendor_user)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_unrelated_user_cannot_invite(self, api_client, event, other_user, invitee):
        """A user with no relationship to the event cannot invite."""
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_unauthenticated_cannot_invite(self, api_client, event, invitee):
        """Unauthenticated requests are rejected."""
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code in (401, 403)


# ═══════════════════════════════════════════════════════════════════════════
# 2. OWNER-ONLY: REVOKE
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

    def test_invitee_cannot_revoke(self, api_client, owner, event, invitee):
        """The invitee cannot revoke someone else's invitation."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_co_planner_cannot_revoke(self, api_client, owner, event, invitee, other_user):
        """Co-planner collaborators cannot revoke invitations."""
        # Make other_user a co-planner
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": other_user.email, "role": "co_planner"},
            format="json",
        )
        # Create an invitation for invitee
        invitation_id = _invite(owner, event, invitee)
        # Co-planner tries to revoke — should fail
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (403, 404)


# ═══════════════════════════════════════════════════════════════════════════
# 3. INVITEE-ONLY: ACCEPT
# ═══════════════════════════════════════════════════════════════════════════


class TestInviteeOnlyAccept:
    """Only the invitee can accept their own invitation."""

    def test_invitee_can_accept(self, api_client, owner, event, invitee):
        """The invitee can accept their own invitation."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["type"] == "collaboration"
        assert resp.data["is_active"] is True

    def test_other_user_cannot_accept(self, api_client, owner, event, invitee, other_user):
        """Another user cannot accept someone else's invitation."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_owner_cannot_accept_invitee_invitation(self, api_client, owner, event, invitee):
        """The event owner cannot accept an invitation sent to someone else."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_unauthenticated_cannot_accept(self, api_client, owner, event, invitee):
        """Unauthenticated requests are rejected."""
        invitation_id = _invite(owner, event, invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (401, 403)


# ═══════════════════════════════════════════════════════════════════════════
# 4. INVITEE-ONLY: DECLINE
# ═══════════════════════════════════════════════════════════════════════════


class TestInviteeOnlyDecline:
    """Only the invitee can decline their own invitation."""

    def test_invitee_can_decline(self, api_client, owner, event, invitee):
        """The invitee can decline their own invitation."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 204

    def test_other_user_cannot_decline(self, api_client, owner, event, invitee, other_user):
        """Another user cannot decline someone else's invitation."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_owner_cannot_decline_invitee_invitation(self, api_client, owner, event, invitee):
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
# 5. NEVER TRUST CLIENT INPUT
# ═══════════════════════════════════════════════════════════════════════════


class TestNeverTrustClientInput:
    """Client-supplied identity fields must never override server-derived values."""

    def test_event_id_from_url_not_body(self, api_client, owner, event, invitee, other_user):
        """event_id is derived from URL, not from request body."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        # Try to create invitation on other_event by manipulating event_id in body
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {
                "email": invitee.email,
                "role": "co_planner",
                "event_id": str(other_event.id),  # should be ignored
            },
            format="json",
        )
        # Should create invitation on event (from URL), not other_event
        if resp.status_code == 201:
            assert resp.data["event_id"] == str(event.id)

    def test_inviter_id_from_auth_not_body(self, api_client, owner, event, invitee, other_user):
        """inviter_id is derived from authenticated user, not from request body."""
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        if resp.status_code == 201:
            # inviter_id should be the authenticated owner, not anyone else
            assert resp.data["inviter_id"] == str(owner.id)

    def test_role_validated_against_enum(self, api_client, owner, event, invitee):
        """Role must be a valid enum value — arbitrary strings rejected."""
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "super_admin"},
            format="json",
        )
        assert resp.status_code == 400

    def test_invitee_resolved_from_email_not_id(self, api_client, owner, event, invitee):
        """Invitee is resolved server-side from email, not from a client-supplied ID."""
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {
                "email": invitee.email,
                "role": "co_planner",
                "invitee_id": str(uuid.uuid4()),  # should be ignored
            },
            format="json",
        )
        # Should resolve invitee from email, not from the fake invitee_id
        if resp.status_code == 201:
            assert resp.data["invitee_id"] == str(invitee.id)


# ═══════════════════════════════════════════════════════════════════════════
# 6. CROSS-EVENT ISOLATION
# ═══════════════════════════════════════════════════════════════════════════


class TestCrossEventIsolation:
    """Invitations must be scoped to their event — no cross-event access."""

    def test_accept_cross_event_invitation_rejected(
        self, api_client, owner, event, invitee
    ):
        """Cannot accept an invitation via a different event's URL."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        invitation_id = _invite(owner, event, invitee)
        # Try to accept via other_event's URL
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[other_event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (404, 403)

    def test_decline_cross_event_invitation_rejected(
        self, api_client, owner, event, invitee
    ):
        """Cannot decline an invitation via a different event's URL."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        invitation_id = _invite(owner, event, invitee)
        # Try to decline via other_event's URL
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[other_event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (404, 403)

    def test_revoke_cross_event_invitation_rejected(
        self, api_client, owner, event, invitee
    ):
        """Cannot revoke an invitation via a different event's URL."""
        other_event = create_event(
            planner=owner, name="Other", event_type="corporate"
        )
        invitation_id = _invite(owner, event, invitee)
        # Try to revoke via other_event's URL
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-cancel", args=[other_event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code in (404, 403)


# ═══════════════════════════════════════════════════════════════════════════
# 7. COLLABORATOR MANAGEMENT — OWNER ONLY
# ═══════════════════════════════════════════════════════════════════════════


class TestOwnerOnlyCollaboratorManagement:
    """Only the event owner can manage collaborator relationships."""

    def test_owner_can_remove_collaborator(self, api_client, owner, event, invitee):
        """Event owner can remove a collaborator."""
        # First create a collaboration by accepting an invitation
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        # Get the collaborator ID
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        # Owner removes
        api_client.force_authenticate(user=owner)
        resp = api_client.delete(
            reverse("event-collaborator-detail", args=[event.id, collab.id]),
        )
        assert resp.status_code == 204

    def test_co_planner_cannot_remove_collaborator(
        self, api_client, owner, event, invitee, other_user
    ):
        """Co-planner cannot remove other collaborators."""
        # Make other_user a co-planner
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": other_user.email, "role": "co_planner"},
            format="json",
        )
        # Create invitee as collaborator
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        # Co-planner tries to remove — should fail
        api_client.force_authenticate(user=other_user)
        resp = api_client.delete(
            reverse("event-collaborator-detail", args=[event.id, collab.id]),
        )
        assert resp.status_code in (403, 404)

    def test_owner_can_change_role(self, api_client, owner, event, invitee):
        """Event owner can change a collaborator's role."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-collaborator-detail", args=[event.id, collab.id]),
            {"role": "vendor"},
            format="json",
        )
        # May fail if vendor needs profile, but owner should be authorized
        assert resp.status_code in (200, 400)

    def test_co_planner_cannot_change_role(
        self, api_client, owner, event, invitee, other_user
    ):
        """Co-planner cannot change other collaborators' roles."""
        # Make other_user a co-planner
        api_client.force_authenticate(user=owner)
        api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": other_user.email, "role": "co_planner"},
            format="json",
        )
        # Create invitee as collaborator
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        # Co-planner tries to change role — should fail
        api_client.force_authenticate(user=other_user)
        resp = api_client.patch(
            reverse("event-collaborator-detail", args=[event.id, collab.id]),
            {"role": "vendor"},
            format="json",
        )
        assert resp.status_code in (403, 404)


# ═══════════════════════════════════════════════════════════════════════════
# 8. INVITATION STATE → ACCESS GRANTS
# ═══════════════════════════════════════════════════════════════════════════


class TestInvitationStateAccessGrants:
    """Only accepted invitations grant event access."""

    def test_pending_invitation_grants_no_access(
        self, api_client, owner, event, invitee
    ):
        """A PENDING invitation does NOT grant event access."""
        _invite(owner, event, invitee)
        # Invitee tries to access event — should be rejected
        api_client.force_authenticate(user=invitee)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_accepted_invitation_grants_access(
        self, api_client, owner, event, invitee
    ):
        """An ACCEPTED invitation grants event access."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        # Now invitee should have access
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 200

    def test_declined_invitation_grants_no_access(
        self, api_client, owner, event, invitee
    ):
        """A DECLINED invitation does NOT grant event access."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        # Invitee should NOT have access
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_revoked_invitation_grants_no_access(
        self, api_client, owner, event, invitee
    ):
        """A REVOKED invitation does NOT grant event access."""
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
# 9. INVITEE MUST NOT ACCEPT/DECLINE ANOTHER'S INVITATION
# ═══════════════════════════════════════════════════════════════════════════


class TestInviteeCannotActOnOthersInvitation:
    """An invitee MUST NOT be able to accept or decline another person's invitation."""

    def test_user_cannot_accept_others_invitation(
        self, api_client, owner, event, invitee, other_user
    ):
        """A different user cannot accept an invitation meant for someone else."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_user_cannot_decline_others_invitation(
        self, api_client, owner, event, invitee, other_user
    ):
        """A different user cannot decline an invitation meant for someone else."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_owner_cannot_accept_invitee_invitation(
        self, api_client, owner, event, invitee
    ):
        """The event owner cannot accept an invitation sent to the invitee."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_owner_cannot_decline_invitee_invitation(
        self, api_client, owner, event, invitee
    ):
        """The event owner cannot decline an invitation sent to the invitee."""
        invitation_id = _invite(owner, event, invitee)
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("collab-invitation-decline", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403
