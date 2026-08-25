"""Authentication tests — every protected endpoint requires valid JWT.

These tests exercise the real Interface → Application → Domain flow.
No mocking of authentication — real DRF permission classes are exercised.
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
    return create_event(planner=planner)


# ---------------------------------------------------------------------------
# Anonymous access — every protected endpoint must return 401
# ---------------------------------------------------------------------------


class TestAnonymousAccess:
    """Anonymous users must not access any Event endpoint."""

    @pytest.mark.parametrize(
        "method,url_name,url_kwargs",
        [
            ("get", "event-list", {}),
            ("post", "event-list", {}),
            ("get", "event-detail", {"event_id": uuid.uuid4()}),
            ("patch", "event-detail", {"event_id": uuid.uuid4()}),
            ("delete", "event-detail", {"event_id": uuid.uuid4()}),
            ("post", "event-status-transition", {"event_id": uuid.uuid4()}),
            ("post", "event-bulk-status-transition", {}),
            ("get", "dashboard-summary", {}),
            ("get", "event-checklists", {"event_id": uuid.uuid4()}),
            ("post", "event-checklists", {"event_id": uuid.uuid4()}),
            ("get", "event-budget-lines", {"event_id": uuid.uuid4()}),
            ("post", "event-budget-lines", {"event_id": uuid.uuid4()}),
            ("get", "event-guests", {"event_id": uuid.uuid4()}),
            ("post", "event-guests", {"event_id": uuid.uuid4()}),
            ("get", "event-timeline-blocks", {"event_id": uuid.uuid4()}),
            ("post", "event-timeline-blocks", {"event_id": uuid.uuid4()}),
            ("get", "event-vendors", {"event_id": uuid.uuid4()}),
            ("post", "event-vendors", {"event_id": uuid.uuid4()}),
            ("get", "event-workspace", {"event_id": uuid.uuid4()}),
        ],
    )
    def test_anonymous_returns_401(self, api_client, method, url_name, url_kwargs):
        url = reverse(url_name, kwargs=url_kwargs) if url_kwargs else reverse(url_name)
        response = getattr(api_client, method)(url, format="json")
        assert response.status_code == 401, (
            f"{method.upper()} {url_name} should return 401 for anonymous, "
            f"got {response.status_code}"
        )


# ---------------------------------------------------------------------------
# Non-planner access — must be rejected
# ---------------------------------------------------------------------------


class TestNonPlannerAccess:
    """Users with role != 'planner' must not access planner endpoints."""

    @pytest.fixture
    def vendor_user(self):
        return create_user(role="vendor")

    def test_vendor_cannot_list_events(self, api_client, vendor_user):
        api_client.force_authenticate(user=vendor_user)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 403

    def test_vendor_cannot_create_event(self, api_client, vendor_user):
        api_client.force_authenticate(user=vendor_user)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "wedding", "event_date": "2030-01-01"},
            format="json",
        )
        assert response.status_code == 403

    def test_vendor_cannot_access_event_detail(self, api_client, vendor_user, event):
        api_client.force_authenticate(user=vendor_user)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 403

    def test_vendor_cannot_access_dashboard(self, api_client, vendor_user):
        api_client.force_authenticate(user=vendor_user)
        response = api_client.get(reverse("dashboard-summary"))
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# Authenticated planner — must succeed
# ---------------------------------------------------------------------------


class TestAuthenticatedPlannerAccess:
    """Authenticated planners must be able to access their own events."""

    def test_planner_can_list_events(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200

    def test_planner_can_create_event(self, api_client, planner):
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

    def test_planner_can_get_own_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 200
        assert response.data["id"] == str(event.id)

    def test_planner_can_update_own_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Updated Name"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "Updated Name"

    def test_planner_can_delete_own_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code == 204
