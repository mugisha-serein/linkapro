"""Collaboration API security tests.

Covers:
- Authentication requirements
- Authorization (owner-only for mutations)
- Cross-event collaborator access
- Self-invitation prevention
- Owner-invitation prevention
- Invalid role rejection
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from interface.events.models import EventCollaborator
from tests.factories import create_event, create_user

pytestmark = pytest.mark.django_db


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
def event(owner):
    return create_event(
        planner=owner,
        name="Collab Test Event",
        event_type="wedding",
        currency="RWF",
    )


class TestCollaboratorAuthentication:
    """Collaboration endpoints must require authentication."""

    def test_list_collaborators_requires_auth(self, api_client, event):
        resp = api_client.get(reverse("event-collaborators", args=[event.id]))
        assert resp.status_code in (401, 403)

    def test_invite_collaborator_requires_auth(self, api_client, event):
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            format="json",
        )
        assert resp.status_code in (401, 403)


class TestCollaboratorAuthorization:
    """Only event owner can invite/remove/change collaborators."""

    def test_non_owner_cannot_list_collaborators(self, api_client, event):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.get(reverse("event-collaborators", args=[event.id]))
        assert resp.status_code in (403, 404)

    def test_non_owner_cannot_invite(self, api_client, event, invitee):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_non_owner_cannot_remove_collaborator(self, api_client, event, owner, invitee):
        api_client.force_authenticate(user=owner)
        # First create a collaborator
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 201
        collab_id = resp.data["id"]

        # Non-owner tries to remove
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.delete(
            reverse("event-collaborator-detail", args=[event.id, collab_id]),
        )
        assert resp.status_code in (403, 404)


class TestCollaboratorSelfInvite:
    """Owner cannot invite themselves as collaborator."""

    def test_owner_cannot_invite_self(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": owner.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code in (400, 403)


class TestCollaboratorInvalidRole:
    """Invalid roles must be rejected."""

    def test_invalid_role_rejected(self, api_client, owner, event, invitee):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "invalid_role"},
            format="json",
        )
        assert resp.status_code in (400, 403)


class TestCollaboratorCrossEvent:
    """Collaborators from event A must not be accessible through event B."""

    def test_cross_event_collaborator_list(self, api_client, owner, event, invitee):
        other_event = create_event(planner=owner, name="Other Event", event_type="corporate")
        # Invite to event A
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 201
        collab_id = resp.data["id"]

        # Try to access via event B
        resp = api_client.delete(
            reverse("event-collaborator-detail", args=[other_event.id, collab_id]),
        )
        assert resp.status_code in (403, 404)


class TestCollaboratorRoleChange:
    """Role changes must require owner authorization."""

    def test_non_owner_cannot_change_role(self, api_client, owner, event, invitee):
        # Create collaborator
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"email": invitee.email, "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 201
        collab_id = resp.data["id"]

        # Non-owner tries to change role
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.patch(
            reverse("event-collaborator-detail", args=[event.id, collab_id]),
            {"role": "vendor_read"},
            format="json",
        )
        assert resp.status_code in (403, 404)
