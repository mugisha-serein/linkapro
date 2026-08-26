"""Authorization tests — IDOR/BOLA protection and ownership enforcement.

These tests verify that User B cannot access, modify, or delete User A's
events through any endpoint. The tests exercise the real Interface →
Application → Domain flow with real permission classes.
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
def owner():
    return create_user(role="planner")


@pytest.fixture
def attacker():
    return create_user(role="planner")


@pytest.fixture
def owner_event(owner):
    return create_event(planner=owner)


# ---------------------------------------------------------------------------
# IDOR: cross-user event access
# ---------------------------------------------------------------------------


class TestEventIDOR:
    """User B must not access User A's events."""

    def test_get_other_users_event_returns_404(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(reverse("event-detail", args=[owner_event.id]))
        assert response.status_code == 404

    def test_update_other_users_event_returns_404(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.patch(
            reverse("event-detail", args=[owner_event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert response.status_code == 404

    def test_delete_other_users_event_returns_404(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.delete(reverse("event-detail", args=[owner_event.id]))
        assert response.status_code == 404

    def test_transition_other_users_event_returns_404(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.post(
            reverse("event-status-transition", args=[owner_event.id]),
            {"status": "active"},
            format="json",
        )
        assert response.status_code == 404

    def test_list_events_excludes_other_users(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 200
        assert len(response.data) == 0

    def test_other_user_event_not_in_bulk_transition(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(owner_event.id)], "status": "active"},
            format="json",
        )
        assert response.status_code == 200
        assert len(response.data["succeeded"]) == 0
        assert len(response.data["failed"]) == 1


# ---------------------------------------------------------------------------
# IDOR: cross-user sub-resource access
# ---------------------------------------------------------------------------


class TestSubResourceIDOR:
    """User B must not access User A's sub-resources."""

    @pytest.fixture
    def owner_checklist(self, owner_event):
        from tests.factories import create_checklist
        return create_checklist(event=owner_event)

    @pytest.fixture
    def owner_guest(self, owner_event):
        from tests.factories import create_guest
        return create_guest(event=owner_event)

    @pytest.fixture
    def owner_budget_line(self, owner_event):
        from tests.factories import create_budget_line
        return create_budget_line(event=owner_event)

    @pytest.fixture
    def owner_timeline_block(self, owner_event):
        from tests.factories import create_timeline_block
        return create_timeline_block(event=owner_event)

    def test_cannot_list_other_users_checklists(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(
            reverse("event-checklists", args=[owner_event.id])
        )
        assert response.status_code == 404

    def test_cannot_create_checklist_on_other_users_event(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.post(
            reverse("event-checklists", args=[owner_event.id]),
            {"name": "Hijacked Checklist"},
            format="json",
        )
        assert response.status_code == 404

    def test_cannot_list_other_users_guests(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(
            reverse("event-guests", args=[owner_event.id])
        )
        assert response.status_code == 404

    def test_cannot_list_other_users_budget_lines(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(
            reverse("event-budget-lines", args=[owner_event.id])
        )
        assert response.status_code == 404

    def test_cannot_list_other_users_timeline_blocks(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(
            reverse("event-timeline-blocks", args=[owner_event.id])
        )
        assert response.status_code == 404

    def test_cannot_access_other_users_workspace(self, api_client, attacker, owner_event):
        api_client.force_authenticate(user=attacker)
        response = api_client.get(
            reverse("event-workspace", args=[owner_event.id])
        )
        assert response.status_code == 404


# ---------------------------------------------------------------------------
# Mass assignment: client must not control protected fields
# ---------------------------------------------------------------------------


class TestMassAssignment:
    """Client must not be able to set planner_id, status, is_deleted, etc."""

    def test_cannot_set_planner_id_on_create(self, api_client, attacker):
        api_client.force_authenticate(user=attacker)
        response = api_client.post(
            reverse("event-list"),
            {
                "name": "Stolen Event",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "planner_id": str(uuid.uuid4()),
            },
            format="json",
        )
        assert response.status_code == 201
        from interface.events.models import Event
        db_event = Event.objects.get(id=response.data["id"])
        assert db_event.planner_id == attacker.id

    def test_cannot_set_status_on_create(self, api_client, owner):
        api_client.force_authenticate(user=owner)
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

    def test_cannot_set_is_deleted_on_update(self, api_client, owner, owner_event):
        api_client.force_authenticate(user=owner)
        response = api_client.patch(
            reverse("event-detail", args=[owner_event.id]),
            {"is_deleted": True},
            format="json",
        )
        assert response.status_code == 200
        owner_event.refresh_from_db()
        assert owner_event.is_deleted is False

    def test_cannot_set_status_via_update(self, api_client, owner, owner_event):
        api_client.force_authenticate(user=owner)
        response = api_client.patch(
            reverse("event-detail", args=[owner_event.id]),
            {"status": "archived"},
            format="json",
        )
        assert response.status_code == 200
        owner_event.refresh_from_db()
        assert owner_event.status == "active"
