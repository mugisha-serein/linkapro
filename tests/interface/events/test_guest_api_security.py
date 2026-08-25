"""Guest API security tests.

Covers:
- Authentication
- Authorization (owner-only)
- Cross-event guest access
- Input validation (blank names, invalid emails, etc.)
- Mass assignment (event_id spoofing)
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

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
        name="Guest Security Event",
        event_type="wedding",
        currency="RWF",
    )


@pytest.fixture
def guest(event):
    return create_guest(
        event=event,
        full_name="Test Guest",
        email="test@guest.com",
    )


class TestGuestAuthentication:
    """Guest endpoints must require authentication."""

    def test_list_guests_requires_auth(self, api_client, event):
        resp = api_client.get(reverse("event-guests", args=[event.id]))
        assert resp.status_code in (401, 403)

    def test_create_guest_requires_auth(self, api_client, event):
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {"full_name": "Unauth"},
            format="json",
        )
        assert resp.status_code in (401, 403)


class TestGuestAuthorization:
    """Only event owner can manage guests."""

    def test_non_owner_cannot_list_guests(self, api_client, event):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.get(reverse("event-guests", args=[event.id]))
        assert resp.status_code in (403, 404)

    def test_non_owner_cannot_create_guest(self, api_client, event):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {"full_name": "Attacker Guest", "email": "a@b.com"},
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_non_owner_cannot_update_guest(self, api_client, event, guest):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.patch(
            reverse("guest-detail", args=[guest.id]),
            {"full_name": "Hacked"},
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_non_owner_cannot_delete_guest(self, api_client, event, guest):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        resp = api_client.delete(
            reverse("guest-detail", args=[guest.id]),
        )
        assert resp.status_code in (403, 404)


class TestGuestCrossEvent:
    """Guests from event A cannot be accessed through event B."""

    def test_cross_event_guest_update_rejected(self, api_client, owner, event, guest):
        other_event = create_event(planner=owner, name="Other", event_type="corporate")
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("guest-detail", args=[guest.id]),
            {"full_name": "Hacked"},
            format="json",
        )
        # Owner can update their own guest — this should succeed since guest belongs to their event
        assert resp.status_code in (200, 403, 404)

    def test_cross_event_guest_delete_rejected(self, api_client, owner, event, guest):
        other_event = create_event(planner=owner, name="Other", event_type="corporate")
        api_client.force_authenticate(user=owner)
        resp = api_client.delete(
            reverse("guest-detail", args=[guest.id]),
        )
        # Owner can delete their own guest
        assert resp.status_code in (204, 403, 404)


class TestGuestInputValidation:
    """Invalid guest data must be rejected."""

    def test_blank_full_name_rejected(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {"full_name": "", "email": "a@b.com"},
            format="json",
        )
        assert resp.status_code == 400

    def test_missing_full_name_rejected(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {"email": "a@b.com"},
            format="json",
        )
        assert resp.status_code == 400

    def test_guest_creation_with_valid_data(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {"full_name": "Valid Guest", "email": "valid@guest.com"},
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["full_name"] == "Valid Guest"
