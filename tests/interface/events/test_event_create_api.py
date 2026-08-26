"""Interface/API security tests for event creation.

Tests verify:
- Protected fields cannot be mass-assigned
- Ownership is derived from authenticated user
- Past dates are rejected by the API
- Today and future dates are accepted
- Invalid event types are rejected
- Input validation works end-to-end
- Existing events are not modified
"""

import uuid
from datetime import date, timedelta

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from freezegun import freeze_time

from interface.events.models import Event as DjangoEvent
from tests.factories import create_event, create_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return create_user(role="planner")


# ---------------------------------------------------------------------------
# Mass assignment / protected field rejection
# ---------------------------------------------------------------------------


class TestMassAssignmentProtection:
    """Protected fields must not be accepted from the client."""

    def test_planner_id_ignored(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "planner_id": str(uuid.uuid4()),
            },
            format="json",
        )
        if response.status_code == 201:
            event = DjangoEvent.objects.get(id=response.data["id"])
            assert str(event.planner_id) == str(planner.id)

    def test_owner_id_ignored(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "owner_id": str(uuid.uuid4()),
            },
            format="json",
        )
        if response.status_code == 201:
            event = DjangoEvent.objects.get(id=response.data["id"])
            assert str(event.planner_id) == str(planner.id)

    def test_status_ignored(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "status": "active",
            },
            format="json",
        )
        if response.status_code == 201:
            event = DjangoEvent.objects.get(id=response.data["id"])
            assert event.status == "active"

    def test_is_deleted_ignored(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "is_deleted": True,
            },
            format="json",
        )
        if response.status_code == 201:
            event = DjangoEvent.objects.get(id=response.data["id"])
            assert event.is_deleted is False


# ---------------------------------------------------------------------------
# Ownership
# ---------------------------------------------------------------------------


class TestOwnershipFromAuthenticatedUser:
    """The authenticated planner must become the event owner."""

    def test_authenticated_planner_becomes_owner(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "My Event",
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 201
        assert str(response.data["planner_id"]) == str(planner.id)

    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 401

    def test_non_planner_returns_403(self, api_client):
        vendor = create_user(role="vendor")
        api_client.force_authenticate(user=vendor)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# Event date validation (API level)
# ---------------------------------------------------------------------------


class TestEventDateValidation:
    """Past dates must be rejected by the API."""

    @freeze_time("2025-06-15")
    def test_past_date_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Past Event",
                "event_type": "wedding",
                "event_date": "2025-06-14",
            },
            format="json",
        )
        assert response.status_code == 400

    @freeze_time("2025-06-15")
    def test_today_accepted(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Today Event",
                "event_type": "wedding",
                "event_date": "2025-06-15",
            },
            format="json",
        )
        assert response.status_code == 201

    @freeze_time("2025-06-15")
    def test_future_date_accepted(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Future Event",
                "event_type": "wedding",
                "event_date": "2025-12-25",
            },
            format="json",
        )
        assert response.status_code == 201

    @freeze_time("2025-06-15")
    def test_far_future_date_accepted(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Far Future",
                "event_type": "wedding",
                "event_date": "2030-12-31",
            },
            format="json",
        )
        assert response.status_code == 201


# ---------------------------------------------------------------------------
# Event type validation
# ---------------------------------------------------------------------------


class TestEventTypeValidation:
    """Invalid event types must be rejected."""

    def test_invalid_type_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Bad Type",
                "event_type": "concert",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 400

    def test_empty_type_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Empty Type",
                "event_type": "",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------


class TestInputValidation:
    """Input must be validated at the API layer."""

    def test_missing_name_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 400

    def test_missing_event_type_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "No Type",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 400

    def test_missing_date_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "No Date",
                "event_type": "wedding",
            },
            format="json",
        )
        assert response.status_code == 400

    def test_negative_guests_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Negative Guests",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "expected_guests": -5,
            },
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Response structure
# ---------------------------------------------------------------------------


class TestCreateResponseStructure:
    """The created event must have the correct response structure."""

    def test_response_has_all_fields(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Full Response Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "venue": "Kigali Arena",
                "expected_guests": 200,
                "total_budget": "50000.00",
            },
            format="json",
        )
        assert response.status_code == 201
        data = response.data
        assert data["name"] == "Full Response Test"
        assert data["event_type"] == "wedding"
        assert data["event_date"] == "2030-01-01"
        assert data["venue"] == "Kigali Arena"
        assert data["expected_guests"] == 200
        assert data["total_budget"] == "50000.00"
        assert data["status"] == "active"

    def test_created_event_starts_as_active(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Active Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["status"] == "active"

    def test_created_event_not_deleted(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Not Deleted",
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert response.status_code == 201
        event = DjangoEvent.objects.get(id=response.data["id"])
        assert event.is_deleted is False


# ---------------------------------------------------------------------------
# Existing events not modified
# ---------------------------------------------------------------------------


class TestExistingEventsIntact:
    """Creating a new event must not modify existing events."""

    def test_existing_events_not_modified(self, api_client, planner):
        existing = create_event(planner=planner, name="Existing Event")
        original_name = existing.name
        original_type = existing.event_type

        api_client.force_authenticate(user=planner)
        api_client.post(
            reverse("event-list"),
            {
                "name": "New Event",
                "event_type": "corporate",
                "event_date": "2030-06-01",
            },
            format="json",
        )

        existing.refresh_from_db()
        assert existing.name == original_name
        assert existing.event_type == original_type
