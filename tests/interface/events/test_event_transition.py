"""Status transition tests — lifecycle state machine and domain guards.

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


# ---------------------------------------------------------------------------
# Valid transitions
# ---------------------------------------------------------------------------


class TestValidTransitions:
    def test_draft_to_active(self, api_client, planner):
        event = create_event(planner=planner, status="draft")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["status"] == "active"

    def test_active_to_completed(self, api_client, planner):
        event = create_event(planner=planner, status="active")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "completed"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["status"] == "completed"

    def test_completed_to_archived(self, api_client, planner):
        event = create_event(planner=planner, status="completed")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "archived"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["status"] == "archived"

    def test_draft_to_cancelled(self, api_client, planner):
        event = create_event(planner=planner, status="draft")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "cancelled"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["status"] == "cancelled"

    def test_active_to_cancelled_returns_400(self, api_client, planner):
        """ACTIVE → CANCELLED is NOT allowed. Only DRAFT → CANCELLED."""
        event = create_event(planner=planner, status="active")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "cancelled"},
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Invalid transitions
# ---------------------------------------------------------------------------


class TestInvalidTransitions:
    def test_draft_to_completed_returns_400(self, api_client, planner):
        event = create_event(planner=planner, status="draft")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "completed"},
            format="json",
        )
        assert response.status_code == 400

    def test_draft_to_archived_returns_400(self, api_client, planner):
        event = create_event(planner=planner, status="draft")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "archived"},
            format="json",
        )
        assert response.status_code == 400

    def test_archived_cannot_transition(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 400

    def test_cancelled_cannot_transition(self, api_client, planner):
        event = create_event(planner=planner, status="cancelled")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 400

    def test_invalid_status_value_returns_400(self, api_client, planner):
        event = create_event(planner=planner, status="draft")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "bogus"},
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Ownership enforcement
# ---------------------------------------------------------------------------


class TestTransitionOwnership:
    def test_cannot_transition_other_users_event(self, api_client, planner):
        event = create_event(planner=planner, status="draft")
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Bulk transition
# ---------------------------------------------------------------------------


class TestBulkTransition:
    def test_bulk_transition_success(self, api_client, planner):
        e1 = create_event(planner=planner, status="completed")
        e2 = create_event(planner=planner, status="completed")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e1.id), str(e2.id)], "status": "archived"},
            format="json",
        )
        assert response.status_code == 200
        assert len(response.data["succeeded"]) == 2

    def test_bulk_transition_partial_failure(self, api_client, planner):
        e1 = create_event(planner=planner, status="completed")
        e2 = create_event(planner=planner, status="draft")
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e1.id), str(e2.id)], "status": "archived"},
            format="json",
        )
        assert response.status_code == 200
        assert str(e1.id) in response.data["succeeded"]
        failed_ids = [f["id"] for f in response.data["failed"]]
        assert str(e2.id) in failed_ids
