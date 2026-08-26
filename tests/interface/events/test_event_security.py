"""Security tests — mass assignment, IDOR, and protected field manipulation.

Tests verify that the API enforces security boundaries and prevents
common attack vectors.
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
# Mass assignment protection
# ---------------------------------------------------------------------------


class TestMassAssignment:
    """Client must not be able to set protected fields through any endpoint."""

    def test_cannot_set_planner_id_on_create(self, api_client, planner):
        spoofed_id = uuid.uuid4()
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Stolen",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "planner_id": str(spoofed_id),
            },
            format="json",
        )
        assert response.status_code == 201
        from interface.events.models import Event
        db_event = Event.objects.get(id=response.data["id"])
        assert db_event.planner_id == planner.id

    def test_cannot_set_status_on_create(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "status": "archived",
            },
            format="json",
        )
        assert response.status_code == 201
        assert response.data["status"] == "active"

    def test_cannot_set_is_deleted_on_update(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"is_deleted": True},
            format="json",
        )
        assert response.status_code == 200
        event.refresh_from_db()
        assert event.is_deleted is False

    def test_cannot_set_status_via_update(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"status": "archived"},
            format="json",
        )
        assert response.status_code == 200
        event.refresh_from_db()
        assert event.status == "active"

    def test_cannot_set_created_at(self, api_client, planner, event):
        original_created = event.created_at
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"created_at": "2000-01-01T00:00:00Z"},
            format="json",
        )
        assert response.status_code == 200
        event.refresh_from_db()
        assert event.created_at == original_created

    def test_extra_fields_are_ignored(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Valid", "injected_field": "malicious"},
            format="json",
        )
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# IDOR protection
# ---------------------------------------------------------------------------


class TestIDORProtection:
    """User B must not access User A's resources through any endpoint."""

    @pytest.fixture
    def attacker(self):
        return create_user(role="planner")

    def test_cannot_get_other_users_event(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(reverse("event-detail", args=[event.id]))
        assert response.status_code == 404

    def test_cannot_update_other_users_event(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert response.status_code == 404

    def test_cannot_delete_other_users_event(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        response = api_client.delete(reverse("event-detail", args=[event.id]))
        assert response.status_code == 404

    def test_cannot_transition_other_users_event(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        response = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 404

    def test_other_users_event_not_in_list(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert len(response.data) == 0


# ---------------------------------------------------------------------------
# Event type validation
# ---------------------------------------------------------------------------


class TestEventTypeSecurity:
    def test_invalid_event_type_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "nonexistent", "event_date": "2030-01-01"},
            format="json",
        )
        assert response.status_code == 400

    def test_empty_event_type_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "", "event_date": "2030-01-01"},
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Date validation
# ---------------------------------------------------------------------------


class TestDateSecurity:
    def test_datetime_rejected_as_date(self, api_client, planner):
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

    def test_invalid_date_format_rejected(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        response = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "wedding", "event_date": "not-a-date"},
            format="json",
        )
        assert response.status_code == 400
