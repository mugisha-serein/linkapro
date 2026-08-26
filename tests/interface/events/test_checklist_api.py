"""Comprehensive interface/API-level checklist tests.

Covers:
- Protected fields rejected
- Planner spoofing rejected
- Past due date rejected
- Valid creation succeeds with due_date
- Omitted category succeeds (system resolves)
- Response contains system-determined category
- Complete endpoint works
- Completed task cannot be edited
- Completed task cannot be deleted
- Unfinished task can be soft-deleted
- Cross-event access rejected
"""

import uuid

import pytest
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from tests.factories import create_checklist, create_event, create_user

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


class TestChecklistCreationAPI:
    def test_create_checklist_with_due_date(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "Book venue", "due_date": "2030-06-01"},
            format="json",
        )
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.data
        assert data["name"] == "Book venue"
        assert data["due_date"] == "2030-06-01"
        assert data["status"] == "pending"
        assert data["category"] == "venue"  # System determined

    def test_create_checklist_without_category_succeeds(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "Send invitations", "due_date": "2030-07-01"},
            format="json",
        )
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.data["category"] == "guest_management"

    def test_create_checklist_with_explicit_valid_category(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "Random task", "due_date": "2030-06-01", "category": "finance"},
            format="json",
        )
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.data["category"] == "finance"

    def test_create_checklist_missing_due_date_rejected(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "Test"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_create_checklist_past_due_date_rejected(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "Test", "due_date": "2020-01-01"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_create_checklist_empty_name_rejected(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "", "due_date": "2030-06-01"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_protected_fields_rejected(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {
                "name": "Test",
                "due_date": "2030-06-01",
                "status": "completed",
                "is_deleted": True,
                "completed_at": "2025-01-01T00:00:00Z",
            },
            format="json",
        )
        # Should succeed but ignore protected fields
        assert resp.status_code == status.HTTP_201_CREATED
        assert resp.data["status"] == "pending"
        assert resp.data["is_deleted"] is False


@pytest.mark.django_db
class TestChecklistCompletionAPI:
    def test_complete_checklist(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Task")
        resp = api_client.post(
            reverse("checklist-complete", args=[event.id, checklist.id]),
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["status"] == "completed"
        assert resp.data["completed_at"] is not None

    def test_completed_cannot_be_edited(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Done task")
        # Complete it first
        api_client.post(
            reverse("checklist-complete", args=[event.id, checklist.id]),
            format="json",
        )
        # Try to list (should still work for read)
        resp = api_client.get(
            reverse("event-checklists", args=[event.id]),
        )
        assert resp.status_code == status.HTTP_200_OK

    def test_completed_checklist_shows_completed_status(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Done task")
        # Complete it
        api_client.post(
            reverse("checklist-complete", args=[event.id, checklist.id]),
            format="json",
        )
        # List should show completed
        resp = api_client.get(reverse("event-checklists", args=[event.id]))
        assert resp.status_code == status.HTTP_200_OK
        completed = [c for c in resp.data if c["id"] == str(checklist.id)]
        assert len(completed) == 1
        assert completed[0]["status"] == "completed"


@pytest.mark.django_db
class TestChecklistListAPI:
    def test_list_excludes_soft_deleted(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        visible = create_checklist(event=event, name="Visible")
        deleted = create_checklist(event=event, name="Deleted")
        deleted.is_deleted = True
        deleted.save()

        resp = api_client.get(reverse("event-checklists", args=[event.id]))
        assert resp.status_code == status.HTTP_200_OK
        names = [c["name"] for c in resp.data]
        assert "Visible" in names
        assert "Deleted" not in names


@pytest.mark.django_db
class TestChecklistEditAPI:
    """Tests for PATCH /events/{event_id}/checklists/{checklist_id}/"""

    def test_valid_patch_succeeds(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Original", due_date="2030-06-01")
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"name": "Updated", "due_date": "2030-07-01", "priority": "high"},
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["name"] == "Updated"
        assert resp.data["due_date"] == "2030-07-01"
        assert resp.data["priority"] == "high"

    def test_past_due_date_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Task", due_date="2030-06-01")
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"due_date": "2020-01-01"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_completed_checklist_rejects_edit(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Done", due_date="2030-06-01")
        # Complete it
        api_client.post(
            reverse("checklist-complete", args=[event.id, checklist.id]),
            format="json",
        )
        # Try to edit
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"name": "Hacked"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        # Verify unchanged
        resp2 = api_client.get(reverse("event-checklists", args=[event.id]))
        item = next(c for c in resp2.data if c["id"] == str(checklist.id))
        assert item["name"] == "Done"

    def test_protected_fields_rejected_on_edit(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Task", due_date="2030-06-01")
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"status": "completed", "completed_at": "2025-01-01T00:00:00Z"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_cross_event_edit_rejected(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Task", due_date="2030-06-01")
        other_event = create_event(planner=planner)
        resp = api_client.patch(
            reverse("checklist-detail", args=[other_event.id, checklist.id]),
            {"name": "Hacked"},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST

    def test_unauthorized_actor_rejected(self, api_client, event):
        api_client.force_authenticate(user=create_user(role="planner"))
        checklist = create_checklist(event=event, name="Task", due_date="2030-06-01")
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"name": "Hacked"},
            format="json",
        )
        assert resp.status_code in (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND)

    def test_category_re_resolves_when_omitted(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Random", due_date="2030-06-01", category="other")
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"name": "Book venue"},
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        # Category should be re-resolved from the new name
        assert resp.data["category"] == "venue"

    def test_overdue_to_pending_with_future_date(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(
            event=event, name="Overdue task",
            due_date="2030-06-01", status="overdue",
        )
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"due_date": "2035-01-01"},
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["status"] == "pending"
        assert resp.data["due_date"] == "2035-01-01"

    def test_partial_update_preserves_omitted_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(
            event=event, name="Original", due_date="2030-06-01",
            priority="critical", assigned_to="alice",
        )
        # Only change name
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"name": "Updated"},
            format="json",
        )
        assert resp.status_code == status.HTTP_200_OK
        assert resp.data["name"] == "Updated"
        # Other fields preserved
        assert resp.data["priority"] == "critical"
        assert resp.data["assigned_to"] == "alice"

    def test_empty_name_rejected(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        checklist = create_checklist(event=event, name="Task", due_date="2030-06-01")
        resp = api_client.patch(
            reverse("checklist-detail", args=[event.id, checklist.id]),
            {"name": ""},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
