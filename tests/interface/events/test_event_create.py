"""Event creation tests — full Interface → Application → Domain flow.

Tests exercise the real serializer → command → handler → domain → repository
path without mocking any layer.
"""

import uuid
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from tests.factories import create_user

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return create_user(role="planner")


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


class TestCreateEventHappyPath:
    def test_create_minimal_event(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "My Wedding",
                "event_type": "wedding",
                "event_date": "2030-12-25",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["name"] == "My Wedding"
        assert response.data["event_type"] == "wedding"
        assert response.data["status"] == "active"
        assert response.data["planner_id"] == str(planner.id)

    def test_create_event_with_all_fields(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Corporate Retreat",
                "event_type": "corporate",
                "event_date": "2030-06-15",
                "venue": "Convention Center",
                "country": "Rwanda",
                "currency": "USD",
                "expected_guests": 200,
                "total_budget": "50000.00",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["venue"] == "Convention Center"
        assert response.data["country"] == "Rwanda"
        assert response.data["currency"] == "USD"
        assert response.data["expected_guests"] == 200
        assert response.data["total_budget"] == "50000.00"

    def test_create_event_with_title_alias(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "title": "Aliased Name",
                "event_type": "wedding",
                "event_date": "2030-12-25",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["name"] == "Aliased Name"

    def test_create_event_with_location_alias(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-12-25",
                "location": "Alias Venue",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["venue"] == "Alias Venue"

    def test_create_event_defaults(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Defaults Test",
                "event_type": "wedding",
                "event_date": "2030-12-25",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["expected_guests"] == 0
        assert response.data["total_budget"] in ("0", "0.0")  # Money repr varies
        assert response.data["currency"] == "RWF"


# ---------------------------------------------------------------------------
# Validation failures
# ---------------------------------------------------------------------------


class TestCreateEventValidation:
    def test_missing_name_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"event_type": "wedding", "event_date": "2030-12-25"},
            format="json",
        )
        assert response.status_code == 400

    def test_missing_event_type_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_date": "2030-12-25"},
            format="json",
        )
        assert response.status_code == 400

    def test_missing_event_date_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "wedding"},
            format="json",
        )
        assert response.status_code == 400

    def test_invalid_event_type_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "nonexistent", "event_date": "2030-12-25"},
            format="json",
        )
        assert response.status_code == 400

    def test_name_too_long_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "x" * 201, "event_type": "wedding", "event_date": "2030-12-25"},
            format="json",
        )
        assert response.status_code == 400

    def test_negative_guests_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-12-25",
                "expected_guests": -1,
            },
            format="json",
        )
        assert response.status_code == 400

    def test_invalid_date_format_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "wedding", "event_date": "not-a-date"},
            format="json",
        )
        assert response.status_code == 400

    def test_datetime_as_date_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-12-25T10:00:00Z",
            },
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Ownership derivation
# ---------------------------------------------------------------------------


class TestCreateEventOwnership:
    def test_owner_is_authenticated_user(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "wedding", "event_date": "2030-12-25"},
            format="json",
        )
        assert response.status_code == 201
        assert response.data["planner_id"] == str(planner.id)

    def test_cannot_create_event_as_another_user(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Stolen",
                "event_type": "wedding",
                "event_date": "2030-12-25",
                "planner_id": str(uuid.uuid4()),
            },
            format="json",
        )
        assert response.status_code == 201
        from interface.events.models import Event
        event = Event.objects.get(id=response.data["id"])
        assert event.planner_id == planner.id
