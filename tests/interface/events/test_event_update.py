"""Event update tests — PATCH endpoint behavior and domain validation.

Tests exercise the real Interface → Application → Domain flow.
"""

import uuid
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.factories import create_event, create_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return create_user(role="planner")


@pytest.fixture
def event(planner):
    return create_event(planner=planner, name="Original Name", status="active")


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


class TestUpdateEventHappyPath:
    def test_update_name(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "New Name"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "New Name"

    def test_update_venue(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"venue": "New Venue"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["venue"] == "New Venue"

    def test_update_event_date(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_date": "2027-06-15"},
            format="json",
        )
        assert response.status_code == 200

    def test_update_expected_guests(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"expected_guests": 500},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["expected_guests"] == 500

    def test_update_total_budget(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"total_budget": "25000.00"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["total_budget"] == "25000.00"

    def test_update_currency(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"currency": "USD"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["currency"] == "USD"

    def test_update_country(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"country": "Kenya"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["country"] == "Kenya"

    def test_partial_update_preserves_other_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Updated"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "Updated"
        assert response.data["event_type"] == "wedding"


# ---------------------------------------------------------------------------
# Validation failures
# ---------------------------------------------------------------------------


class TestUpdateEventValidation:
    def test_name_too_long_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "x" * 201},
            format="json",
        )
        assert response.status_code == 400

    def test_invalid_event_type_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_type": "nonexistent"},
            format="json",
        )
        assert response.status_code == 400

    def test_negative_guests_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"expected_guests": -5},
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Domain state guards
# ---------------------------------------------------------------------------


class TestUpdateEventDomainGuards:
    def test_cannot_update_archived_event(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        # IsEventOwner returns 403 for non-writable events, or 400 from domain
        assert response.status_code in (400, 403)

    def test_cannot_update_cancelled_event(self, api_client, planner):
        event = create_event(planner=planner, status="cancelled")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        assert response.status_code in (400, 403)

    def test_cannot_update_deleted_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        event.refresh_from_db()
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        # Deleted event may be 404 (IsEventOwner writable check) or 400 (domain)
        assert response.status_code in (400, 403, 404)


# ---------------------------------------------------------------------------
# Ownership enforcement
# ---------------------------------------------------------------------------


class TestUpdateEventOwnership:
    def test_cannot_update_other_users_event(self, api_client, planner, event):
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert response.status_code == 404
        event.refresh_from_db()
        assert event.name == "Original Name"
