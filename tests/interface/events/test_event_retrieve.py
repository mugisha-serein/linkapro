"""Event retrieval tests — list and detail endpoint behavior.

Tests exercise the real Interface → Application → Domain flow.
"""

import uuid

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
    return create_event(planner=planner, name="Test Event", status="active")


# ---------------------------------------------------------------------------
# List events
# ---------------------------------------------------------------------------


class TestListEvents:
    def test_list_returns_own_events(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["id"] == str(event.id)

    def test_list_excludes_deleted_events(self, api_client, planner, event):
        event.is_deleted = True
        event.save()
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert len(response.data) == 0

    def test_list_excludes_other_users_events(self, api_client, planner, event):
        other_user = create_user(role="planner")
        create_event(planner=other_user, name="Other Event")
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert len(response.data) == 1

    def test_list_status_filter(self, api_client, planner, event):
        create_event(planner=planner, status="completed")
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list") + "?status=active")
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["status"] == "active"

    def test_list_invalid_status_filter_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list") + "?status=bogus")
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Get event detail
# ---------------------------------------------------------------------------


class TestGetEventDetail:
    def test_get_own_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 200
        assert response.data["id"] == str(event.id)
        assert response.data["name"] == "Test Event"

    def test_get_nonexistent_event_returns_404(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[uuid.uuid4()]))
        assert response.status_code == 404

    def test_response_contains_all_expected_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 200
        expected_fields = {
            "id", "planner_id", "name", "event_type", "event_date",
            "venue", "country", "currency", "expected_guests",
            "total_budget", "status", "created_at", "updated_at",
            "vendors_count", "progress_percent",
        }
        assert expected_fields.issubset(set(response.data.keys()))

    def test_event_type_is_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert isinstance(response.data["event_type"], str)

    def test_status_is_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert isinstance(response.data["status"], str)

    def test_total_budget_is_string(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert isinstance(response.data["total_budget"], str)
