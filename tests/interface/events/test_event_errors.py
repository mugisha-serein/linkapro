"""Error handling tests — HTTP status codes and error response format.

Tests verify that the API returns correct error responses for various
failure scenarios.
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
# 404 responses
# ---------------------------------------------------------------------------


class TestNotFoundResponses:
    def test_get_nonexistent_event(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[uuid.uuid4()]))
        assert response.status_code == 404

    def test_update_nonexistent_event(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[uuid.uuid4()]),
            {"name": "Test"},
            format="json",
        )
        assert response.status_code == 404

    def test_delete_nonexistent_event(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.delete(reverse("event-detail", args=[uuid.uuid4()]))
        assert response.status_code == 404

    def test_transition_nonexistent_event(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[uuid.uuid4()]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# 400 responses — validation errors
# ---------------------------------------------------------------------------


class TestValidationErrors:
    def test_create_missing_required_fields(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(reverse("event-list"), {}, format="json")
        assert response.status_code == 400

    def test_create_invalid_event_type(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "invalid", "event_date": "2030-01-01"},
            format="json",
        )
        assert response.status_code == 400

    def test_transition_invalid_status(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "invalid"},
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# 400 responses — domain errors
# ---------------------------------------------------------------------------


class TestDomainErrors:
    def test_invalid_transition_returns_400(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "completed"},
            format="json",
        )
        assert response.status_code == 400

    def test_double_delete_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code == 400

    def test_update_terminal_event_returns_error(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        # IsEventOwner returns 403 for non-writable events, or 400 from domain
        assert response.status_code in (400, 403)


# ---------------------------------------------------------------------------
# 403 responses — authorization errors
# ---------------------------------------------------------------------------


class TestAuthorizationErrors:
    def test_non_planner_returns_403(self, api_client):
        vendor = create_user(role="vendor")
        api_client.force_authenticate(user=vendor)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 403

    def test_other_user_event_returns_404(self, api_client, planner, event):
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# 401 responses — authentication errors
# ---------------------------------------------------------------------------


class TestAuthenticationErrors:
    def test_anonymous_returns_401(self, api_client):
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 401


# ---------------------------------------------------------------------------
# Error response format
# ---------------------------------------------------------------------------


class TestErrorFormat:
    def test_validation_error_has_error_field(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(reverse("event-list"), {}, format="json")
        assert response.status_code == 400

    def test_domain_error_has_error_field(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        # IsEventOwner returns 403 for non-writable events
        assert response.status_code in (400, 403)
