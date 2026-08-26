"""Serialization tests — response format and DTO mapping correctness.

Tests verify that the response serializer correctly maps DTOs to JSON.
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
    return create_event(
        planner=planner,
        name="Serialization Test",
        event_type="wedding",
        venue="Test Venue",
        country="Rwanda",
        currency="RWF",
        expected_guests=100,
        total_budget=5000.00,
    )


# ---------------------------------------------------------------------------
# Event response format
# ---------------------------------------------------------------------------


class TestEventResponseFormat:
    def test_response_has_all_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 200
        expected = {
            "id", "planner_id", "name", "event_type", "event_date",
            "venue", "country", "currency", "expected_guests",
            "total_budget", "status", "created_at", "updated_at",
            "vendors_count", "progress_percent",
        }
        assert expected.issubset(set(response.data.keys()))

    def test_id_is_uuid_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert isinstance(response.data["id"], str)
        uuid.UUID(response.data["id"])  # Should not raise

    def test_planner_id_is_uuid_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert isinstance(response.data["planner_id"], str)
        uuid.UUID(response.data["planner_id"])

    def test_event_type_is_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["event_type"] == "wedding"

    def test_status_is_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["status"] == "active"

    def test_total_budget_is_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["total_budget"] == "5000.00"

    def test_event_date_is_iso_format(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        # Should be parseable as a date
        from datetime import date
        date.fromisoformat(response.data["event_date"])

    def test_created_at_is_iso_format(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["created_at"] is not None
        from datetime import datetime
        datetime.fromisoformat(response.data["created_at"].replace("Z", "+00:00"))

    def test_vendors_count_defaults_to_zero(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["vendors_count"] == 0

    def test_progress_percent_defaults_to_zero(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["progress_percent"] == 0.0


# ---------------------------------------------------------------------------
# Country / Currency
# ---------------------------------------------------------------------------


class TestCountryCurrencySerialization:
    def test_country_in_response(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["country"] == "Rwanda"

    def test_currency_in_response(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["currency"] == "RWF"

    def test_country_in_create_response(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-12-25",
                "country": "Kenya",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["country"] == "Kenya"

    def test_null_venue_in_response(self, api_client, planner):
        event = create_event(planner=planner, venue=None)
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.data["venue"] is None


# ---------------------------------------------------------------------------
# List response format
# ---------------------------------------------------------------------------


class TestListResponseFormat:
    def test_list_returns_array(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert isinstance(response.data, list)

    def test_list_items_have_same_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))
        assert len(response.data) == 1
        assert "id" in response.data[0]
        assert "name" in response.data[0]
        assert "status" in response.data[0]
