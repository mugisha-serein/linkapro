"""Accept invitation atomicity tests.

Verifies that the accept invitation flow is atomic:
  - Either invitation=ACCEPTED AND collaboration=ACTIVE are committed
  - Or neither change is committed

Also verifies the full spec flow:
  Interface → AcceptInvitationCommand → Application handler →
  Load invitation → Verify invitee → Verify PENDING → Verify not expired →
  Domain accepts → Create Collaboration → Persist atomically →
  Dispatch events → Return DTO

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
def event(owner):
    return create_event(
        planner=owner,
        name="Atomicity Test Event",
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
# 1. ATOMICITY: BOTH OR NEITHER
# ═══════════════════════════════════════════════════════════════════════════


class TestAcceptAtomicity:
    """Acceptance must be atomic: invitation=ACCEPTED AND collaboration=ACTIVE."""

    def test_accept_creates_both_invitation_and_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Successful accept must create both invitation and collaboration."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201

        # Verify invitation is ACCEPTED
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "accepted"
        assert invitation.accepted_at is not None

        # Verify collaboration is ACTIVE
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        assert collab is not None
        assert collab.role == "co_planner"

    def test_accept_returns_collaboration_dto(
        self, api_client, owner, event, invitee
    ):
        """Accept must return a collaboration DTO, not an invitation DTO."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["type"] == "collaboration"
        assert resp.data["is_active"] is True
        assert resp.data["user_id"] == str(invitee.id)
        assert resp.data["role"] == "co_planner"

    def test_accept_preserves_invitation_metadata(
        self, api_client, owner, event, invitee
    ):
        """Accept must preserve invitation metadata (inviter, role, etc.)."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201

        # Verify collaboration references the original invitation's metadata
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        assert collab.invited_by_id == owner.id
        assert collab.role == "co_planner"  # role preserved from invitation


# ═══════════════════════════════════════════════════════════════════════════
# 2. FAILURE ROLLBACK: NEITHER IS COMMITTED
# ═══════════════════════════════════════════════════════════════════════════


class TestAcceptFailureRollback:
    """On failure, neither invitation nor collaboration should be persisted."""

    def test_reject_already_accepted_does_not_create_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Double-accept must not create a duplicate collaboration.

        Acceptance is idempotent: second accept returns 200 with the
        existing collaboration, not 409.
        """
        invitation_id = _invite(owner, event, invitee)

        # First accept — succeeds
        api_client.force_authenticate(user=invitee)
        resp1 = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp1.status_code == 201

        # Second accept — idempotent, returns existing collaboration
        resp2 = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp2.status_code == 200

        # Only one collaboration should exist
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        assert collabs.count() == 1

    def test_reject_wrong_user_does_not_create_collaboration(
        self, api_client, owner, event, invitee, other_user
    ):
        """Accepting someone else's invitation must not create a collaboration."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

        # No collaboration should be created
        collabs = EventCollaborator.objects.filter(
            event=event, user=other_user, is_active=True
        )
        assert collabs.count() == 0

        # Invitation should still be PENDING
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "pending"

    def test_reject_expired_does_not_create_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Accepting an expired invitation must not create a collaboration."""
        invitation_id = _invite(owner, event, invitee)

        # Manually expire the invitation
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        from django.utils import timezone as django_timezone
        from datetime import timedelta

        invitation.expires_at = django_timezone.now() - timedelta(hours=1)
        invitation.save()

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

        # No collaboration should be created
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        assert collabs.count() == 0

    def test_reject_nonexistent_invitation_does_not_create_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Accepting a nonexistent invitation must not create a collaboration."""
        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse(
                "collab-invitation-accept",
                args=[event.id, uuid.uuid4()],
            ),
            format="json",
        )
        assert resp.status_code == 404

        # No collaboration should be created
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        assert collabs.count() == 0


# ═══════════════════════════════════════════════════════════════════════════
# 3. RE-ENTRANCY GUARD
# ═══════════════════════════════════════════════════════════════════════════


class TestAcceptReEntrancy:
    """Accept must handle concurrent/sequential accept attempts gracefully."""

    def test_sequential_accepts_do_not_duplicate_collaboration(
        self, api_client, owner, event, invitee
    ):
        """Multiple sequential accepts must not create duplicate collaborations.

        Acceptance is idempotent: repeated acceptance returns the existing
        collaboration with 200, not 409.
        """
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)

        # First accept
        resp1 = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp1.status_code == 201

        # Second accept (invitation already ACCEPTED) — idempotent
        resp2 = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp2.status_code == 200

        # Only one collaboration
        collabs = EventCollaborator.objects.filter(
            event=event, user=invitee, is_active=True
        )
        assert collabs.count() == 1

    def test_accept_after_accept_returns_existing_collaboration(
        self, api_client, owner, event, invitee
    ):
        """If collaboration already exists, accept should return it (not duplicate).

        Acceptance is idempotent: returns 200 with the existing collaboration.
        """
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)

        # First accept
        resp1 = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp1.status_code == 201
        collab_id_1 = resp1.data["id"]

        # Second accept — idempotent, returns existing collaboration
        resp2 = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp2.status_code == 200
        assert resp2.data["id"] == collab_id_1


# ═══════════════════════════════════════════════════════════════════════════
# 4. SPEC FLOW VERIFICATION
# ═══════════════════════════════════════════════════════════════════════════


class TestAcceptSpecFlow:
    """Verify the full spec flow step by step."""

    def test_load_invitation_from_db(self, api_client, owner, event, invitee):
        """Invitation must be loaded from DB, not from client input."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201

        # Invitation was loaded and updated in DB
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        assert invitation.status == "accepted"

    def test_verify_invitee_matches_actor(
        self, api_client, owner, event, invitee, other_user
    ):
        """Only the intended invitee can accept — actor must match invitee."""
        invitation_id = _invite(owner, event, invitee)

        # Wrong user tries to accept
        api_client.force_authenticate(user=other_user)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 403

    def test_verify_pending_status(self, api_client, owner, event, invitee):
        """Invitation must be PENDING to accept (or idempotent if already accepted)."""
        invitation_id = _invite(owner, event, invitee)

        # Accept once — succeeds
        api_client.force_authenticate(user=invitee)
        api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )

        # Try again — idempotent, returns existing collaboration
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 200

    def test_verify_not_expired(self, api_client, owner, event, invitee):
        """Invitation must not be expired to accept."""
        invitation_id = _invite(owner, event, invitee)

        # Expire the invitation
        invitation = DjangoInvitation.objects.get(id=invitation_id)
        from django.utils import timezone as django_timezone
        from datetime import timedelta

        invitation.expires_at = django_timezone.now() - timedelta(hours=1)
        invitation.save()

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 410

    def test_event_id_derived_from_url(self, api_client, owner, event, invitee):
        """event_id must come from the URL, not from client input."""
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
        # Should fail — invitation belongs to event, not other_event
        assert resp.status_code in (403, 404)

    def test_collaboration_role_matches_invitation_role(
        self, api_client, owner, event, invitee
    ):
        """Collaboration role must match the invitation role."""
        invitation_id = _invite(owner, event, invitee)

        api_client.force_authenticate(user=invitee)
        resp = api_client.post(
            reverse("collab-invitation-accept", args=[event.id, invitation_id]),
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["role"] == "co_planner"

        # Verify in DB
        collab = EventCollaborator.objects.get(
            event=event, user=invitee, is_active=True
        )
        assert collab.role == "co_planner"
