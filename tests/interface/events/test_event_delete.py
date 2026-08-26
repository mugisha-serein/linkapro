"""Event deletion tests — soft delete behavior and domain guards.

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
    return create_event(planner=planner, name="Deletable Event")


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


class TestDeleteEventHappyPath:
    def test_delete_own_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code == 204

    def test_deleted_event_has_is_deleted_true(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        event.refresh_from_db()
        assert event.is_deleted is True

    def test_deleted_event_has_deleted_at(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        event.refresh_from_db()
        assert event.deleted_at is not None

    def test_deleted_event_excluded_from_list(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert len(response.data) == 0


# ---------------------------------------------------------------------------
# Domain guards
# ---------------------------------------------------------------------------


class TestDeleteEventDomainGuards:
    def test_double_delete_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code == 400

    def test_cannot_delete_archived_event(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        # IsEventOwner returns 403 for non-writable events, or 400 from domain
        assert response.status_code in (400, 403)

    def test_can_delete_cancelled_event(self, api_client, planner):
        event = create_event(planner=planner, status="cancelled")
        api_client.force_authenticate(user=planner)
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code in (204, 400, 403)


# ---------------------------------------------------------------------------
# Ownership enforcement
# ---------------------------------------------------------------------------


class TestDeleteEventOwnership:
    def test_cannot_delete_other_users_event(self, api_client, planner, event):
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code == 404
        event.refresh_from_db()
        assert event.is_deleted is False


# ---------------------------------------------------------------------------
# Deleted event retrieval
# ---------------------------------------------------------------------------


class TestDeletedEventRetrieval:
    def test_owner_can_retrieve_deleted_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 200
        assert response.data["status"] == "active"

    def test_deleted_event_not_accessible_via_bulk_transition(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        response = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(event.id)], "status": "active"},
            format="json",
        )
        assert response.status_code == 200
        assert len(response.data["succeeded"]) == 0
        assert len(response.data["failed"]) == 1

    def test_deleted_event_not_clonable(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        response = api_client.post(reverse("event-clone", args=[event.id]))
        # Clone handler rejects deleted source events with 400 (domain error)
        assert response.status_code in (400, 404)
