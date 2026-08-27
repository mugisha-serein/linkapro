"""Vendor access model — comprehensive security tests.

Vendor is STRICTLY READ-ONLY.  Vendors may only:
  1. Event basic details (name, event_type, event_date, venue, expected_guests)
  2. Timeline (vendor-visible blocks, dates, times, scheduling)

Vendor MUST NOT:
  - edit / create / delete / restore / clone event
  - change lifecycle
  - view / modify budget
  - view / modify guests
  - view / modify checklists
  - view / modify workspace
  - manage collaborators
  - send / modify invitations
  - change ownership

All tests exercise the real Interface layer.  No mocking.
"""

import uuid
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone as django_timezone
from rest_framework.test import APIClient

from interface.events.models import (
    Event,
    EventCollaborator,
    TimelineBlock,
)
from tests.factories import (
    create_budget_line,
    create_checklist,
    create_checklist_item,
    create_event,
    create_guest,
    create_timeline_block,
    create_user,
)

pytestmark = pytest.mark.django_db


# ── Fixtures ─────────────────────────────────────────────────────────


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return create_user(role="planner")


@pytest.fixture
def vendor():
    return create_user(role="vendor")


@pytest.fixture
def other_planner():
    return create_user(role="planner")


@pytest.fixture
def event(planner):
    return create_event(
        planner=planner,
        name="Vendor Test Wedding",
        event_type="wedding",
        event_date=django_timezone.now().date() + timedelta(days=30),
        venue="Kigali Convention Centre",
        expected_guests=150,
        total_budget=5_000_000.00,
        currency="RWF",
        country="Rwanda",
    )


@pytest.fixture
def timeline_block(event):
    return create_timeline_block(
        event=event,
        title="Ceremony",
        start_time=django_timezone.now() + timedelta(hours=2),
        end_time=django_timezone.now() + timedelta(hours=3),
        description="Main wedding ceremony",
        location="Garden Hall",
        order=0,
    )


@pytest.fixture
def vendor_collaboration(event, vendor):
    return EventCollaborator.objects.create(
        event=event,
        user=vendor,
        role=EventCollaborator.Role.VENDOR,
        invited_by=event.planner,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1. VENDOR EVENT LIST — vendor-safe fields only
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorEventList:
    """Vendor event list must expose only vendor-safe fields."""

    def test_list_returns_only_safe_fields(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """List must NOT include total_budget, planner_id, or internal fields."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("vendor-portal-events"))
        assert resp.status_code == 200
        results = resp.data["results"]
        assert len(results) == 1
        item = results[0]

        # Fields that MUST be present
        assert "id" in item
        assert "name" in item
        assert "event_type" in item
        assert "event_date" in item
        assert "venue" in item
        assert "status" in item
        assert "country" in item
        assert "currency" in item

        # Fields that MUST NOT be present
        assert "total_budget" not in item
        assert "planner_id" not in item
        assert "planner_name" not in item
        assert "is_deleted" not in item
        assert "template_version" not in item
        assert "expected_guests" not in item  # not in list view per spec

    def test_list_excludes_events_vendor_has_no_access_to(
        self, api_client, vendor, event, planner, vendor_collaboration
    ):
        """Vendor must only see events they are assigned to."""
        other_event = create_event(
            planner=planner,
            name="Other Event",
            event_type="corporate",
        )
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("vendor-portal-events"))
        assert resp.status_code == 200
        ids = [e["id"] for e in resp.data["results"]]
        assert str(other_event.id) not in ids
        assert str(event.id) in ids

    def test_list_excludes_inactive_collaborations(
        self, api_client, vendor, event
    ):
        """Inactive/deactivated collaborations must NOT grant access."""
        EventCollaborator.objects.create(
            event=event,
            user=vendor,
            role=EventCollaborator.Role.VENDOR,
            is_active=False,
        )
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("vendor-portal-events"))
        assert resp.status_code == 200
        assert resp.data["count"] == 0

    def test_unauthenticated_cannot_list(self, api_client):
        """Unauthenticated requests must be rejected."""
        resp = api_client.get(reverse("vendor-portal-events"))
        assert resp.status_code == 401 or resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 2. VENDOR EVENT DETAIL — vendor-safe fields only, no budget leak
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorEventDetail:
    """Vendor event detail must expose only vendor-safe fields."""

    def test_detail_returns_safe_fields_only(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """Detail must include expected_guests but NOT total_budget or planner."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )
        assert resp.status_code == 200
        data = resp.data

        # Fields that MUST be present
        assert "id" in data
        assert "name" in data
        assert "event_type" in data
        assert "event_date" in data
        assert "venue" in data
        assert "expected_guests" in data
        assert "status" in data
        assert "country" in data
        assert "currency" in data

        # Fields that MUST NOT be present — budget leak prevention
        assert "total_budget" not in data, "total_budget must NOT be exposed to vendors"
        assert "planner_id" not in data
        assert "planner_name" not in data
        assert "is_deleted" not in data
        assert "template_version" not in data
        assert "deleted_at" not in data
        assert "updated_at" not in data  # internal metadata

    def test_detail_404_for_unassigned_event(
        self, api_client, vendor, planner
    ):
        """Vendor must get 404 for events they are NOT assigned to."""
        unassigned = create_event(planner=planner, name="Secret Event")
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[unassigned.id])
        )
        assert resp.status_code == 404

    def test_detail_404_for_deleted_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """Deleted events must not be visible to vendors."""
        event.is_deleted = True
        event.save()
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )
        assert resp.status_code == 404

    def test_detail_404_for_nonexistent_event(self, api_client, vendor):
        """Non-existent event IDs must return 404."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[uuid.uuid4()])
        )
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════
# 3. VENDOR MUST NOT MUTATE — all write methods blocked on vendor endpoints
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorWriteBlocked:
    """All write HTTP methods must be rejected on vendor portal endpoints."""

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    def test_detail_write_methods_return_405(
        self, api_client, vendor, event, vendor_collaboration, method
    ):
        """POST/PUT/PATCH/DELETE on event detail must return 405."""
        api_client.force_authenticate(user=vendor)
        url = reverse("vendor-portal-event-detail", args=[event.id])
        resp = getattr(api_client, method)(url, {}, format="json")
        assert resp.status_code == 405
        assert "read-only" in resp.data["error"].lower()

    @pytest.mark.parametrize("method", ["post", "put", "patch", "delete"])
    def test_timeline_write_methods_return_405(
        self, api_client, vendor, event, vendor_collaboration, method
    ):
        """POST/PUT/PATCH/DELETE on timeline must return 405."""
        api_client.force_authenticate(user=vendor)
        url = reverse("vendor-portal-event-timeline", args=[event.id])
        resp = getattr(api_client, method)(url, {}, format="json")
        assert resp.status_code == 405
        assert "read-only" in resp.data["error"].lower()


# ═══════════════════════════════════════════════════════════════════════════
# 4. VENDOR MUST NOT ACCESS PLANNER-ONLY ENDPOINTS
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotAccessPlannerEndpoints:
    """Vendors must be blocked from all planner-gated endpoints."""

    def test_cannot_access_event_detail_view(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 403

    def test_cannot_update_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """PATCH /events/{id}/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hacked"},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_delete_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """DELETE /events/{id}/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.delete(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 403

    def test_cannot_transition_status(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/status/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "completed"},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_clone_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/clone/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-clone", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_restore_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/restore/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-restore", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_complete_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/complete/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-complete", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_cancel_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/cancel/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-cancel", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_archive_event(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/archive/ requires IsPlanner — vendor must get 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-archive", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 5. VENDOR MUST NOT ACCESS BUDGET
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotAccessBudget:
    """Vendors must not be able to view or modify budget lines."""

    def test_cannot_list_budget_lines(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/budget-lines/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("event-budget-lines", args=[event.id]))
        assert resp.status_code == 403

    def test_cannot_create_budget_line(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/budget-lines/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-budget-lines", args=[event.id]),
            {"category": "venue", "description": "Hack", "estimated_cost": 100},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 6. VENDOR MUST NOT ACCESS GUESTS
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotAccessGuests:
    """Vendors must not be able to view or modify guests."""

    def test_cannot_list_guests(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/guests/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("event-guests", args=[event.id]))
        assert resp.status_code == 403

    def test_cannot_create_guest(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/guests/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {"full_name": "Hacked Guest", "email": "hack@test.com"},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 7. VENDOR MUST NOT ACCESS CHECKLISTS
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotAccessChecklists:
    """Vendors must not be able to view or modify checklists."""

    def test_cannot_list_checklists(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/checklists/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("event-checklists", args=[event.id]))
        assert resp.status_code == 403

    def test_cannot_create_checklist(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/checklists/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-checklists", args=[event.id]),
            {"name": "Hacked Checklist", "due_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 8. VENDOR MUST NOT ACCESS WORKSPACE
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotAccessWorkspace:
    """Vendors must not be able to view or modify workspace."""

    def test_cannot_access_workspace(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/workspace/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("event-workspace", args=[event.id]))
        assert resp.status_code == 403

    def test_cannot_access_workspace_timeline(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/workspace/timeline/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("event-workspace-timeline", args=[event.id])
        )
        assert resp.status_code == 403

    def test_cannot_access_workspace_tasks(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/workspace/tasks/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("event-workspace-tasks", args=[event.id])
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 9. VENDOR MUST NOT MANAGE COLLABORATORS
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotManageCollaborators:
    """Vendors must not be able to view or modify collaborators."""

    def test_cannot_list_collaborators(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/{id}/collaborators/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("event-collaborators", args=[event.id])
        )
        assert resp.status_code == 403

    def test_cannot_add_collaborator(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/collaborators/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-collaborators", args=[event.id]),
            {"user_id": str(uuid.uuid4()), "role": "co_planner"},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 10. VENDOR MUST NOT SEND INVITATIONS
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotSendInvitations:
    """Vendors must not be able to send invitations or reminders."""

    def test_cannot_send_bulk_invitations(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/guests/send-bulk-invitations/ requires IsPlanner."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("guest-bulk-invitations", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403

    def test_cannot_send_bulk_reminders(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """POST /events/{id}/guests/send-bulk-reminders/ requires IsPlanner."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("guest-bulk-reminders", args=[event.id]),
            {},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 11. VENDOR MUST NOT CHANGE OWNERSHIP
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotChangeOwnership:
    """Vendors must not be able to change event ownership."""

    def test_cannot_update_event_planner(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """PATCH /events/{id}/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"planner_id": str(uuid.uuid4())},
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 12. VENDOR TIMELINE — vendor-safe fields only
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorTimeline:
    """Vendor timeline must expose only vendor-safe fields."""

    def test_timeline_returns_safe_fields(
        self, api_client, vendor, event, vendor_collaboration, timeline_block
    ):
        """Timeline blocks must include title, times, description, location."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-timeline", args=[event.id])
        )
        assert resp.status_code == 200
        assert len(resp.data) == 1
        block = resp.data[0]

        # Required fields
        assert "id" in block
        assert "title" in block
        assert "start_time" in block
        assert "end_time" in block
        assert "description" in block
        assert "location" in block
        assert "order" in block

        # Verify values
        assert block["title"] == "Ceremony"
        assert block["description"] == "Main wedding ceremony"
        assert block["location"] == "Garden Hall"

        # Fields that MUST NOT be present
        assert "event_id" not in block, "event_id should not leak in timeline blocks"

    def test_timeline_404_for_unassigned_event(
        self, api_client, vendor, planner
    ):
        """Vendor must get 404 for timeline of events they are NOT assigned to."""
        other_event = create_event(planner=planner, name="Secret")
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-timeline", args=[other_event.id])
        )
        assert resp.status_code == 404

    def test_timeline_empty_when_no_blocks(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """Timeline must return empty list when no blocks exist."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-timeline", args=[event.id])
        )
        assert resp.status_code == 200
        assert resp.data == []

    def test_timeline_ordered_by_order_then_start_time(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """Timeline blocks must be ordered by order then start_time."""
        block_b = create_timeline_block(
            event=event,
            title="Reception",
            start_time=django_timezone.now() + timedelta(hours=4),
            end_time=django_timezone.now() + timedelta(hours=6),
            order=1,
        )
        block_a = create_timeline_block(
            event=event,
            title="Cocktail",
            start_time=django_timezone.now() + timedelta(hours=3),
            end_time=django_timezone.now() + timedelta(hours=4),
            order=0,
        )
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-timeline", args=[event.id])
        )
        assert resp.status_code == 200
        titles = [b["title"] for b in resp.data]
        assert titles == ["Cocktail", "Reception"]


# ═══════════════════════════════════════════════════════════════════════════
# 13. VENDOR MUST NOT ACCESS DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotAccessDashboard:
    """Vendors must not be able to access the planner dashboard."""

    def test_cannot_access_dashboard(
        self, api_client, vendor, event, vendor_collaboration
    ):
        """GET /events/dashboard-summary/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("dashboard-summary"))
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 14. VENDOR MUST NOT CREATE EVENTS
# ═══════════════════════════════════════════════════════════════════════════


class TestVendorCannotCreateEvents:
    """Vendors must not be able to create events."""

    def test_cannot_create_event(self, api_client, vendor):
        """POST /events/ requires IsPlanner — vendor gets 403."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.post(
            reverse("event-list"),
            {
                "name": "Hacked Event",
                "event_type": "wedding",
                "event_date": "2030-01-01",
            },
            format="json",
        )
        assert resp.status_code == 403


# ═══════════════════════════════════════════════════════════════════════════
# 15. UNASSIGNED VENDOR — 404 on all vendor portal endpoints
# ═══════════════════════════════════════════════════════════════════════════


class TestUnassignedVendor:
    """Vendors with no collaboration must get 404 on all vendor portal endpoints."""

    def test_list_shows_no_events(self, api_client, vendor, event):
        """Unassigned vendor must see empty event list."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(reverse("vendor-portal-events"))
        assert resp.status_code == 200
        assert resp.data["count"] == 0

    def test_detail_returns_404(self, api_client, vendor, event):
        """Unassigned vendor must get 404 on event detail."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )
        assert resp.status_code == 404

    def test_timeline_returns_404(self, api_client, vendor, event):
        """Unassigned vendor must get 404 on event timeline."""
        api_client.force_authenticate(user=vendor)
        resp = api_client.get(
            reverse("vendor-portal-event-timeline", args=[event.id])
        )
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════
# 16. LEGACY vendor_read ROLE — no longer insertable via CHECK constraint
# ═══════════════════════════════════════════════════════════════════════════


class TestLegacyVendorReadRole:
    """Legacy 'vendor_read' role is no longer insertable.

    The valid_collaborator_role CHECK constraint now prevents 'vendor_read'
    from being inserted.  This class verifies the constraint works correctly.
    Legacy data from pre-constraint migrations is handled by the repository's
    _ROLE_MAP which maps 'vendor_read' → VENDOR on read.
    """

    def test_vendor_read_rejected_by_check_constraint(self, api_client, vendor, event):
        """'vendor_read' must be rejected by the CHECK constraint."""
        from django.db import IntegrityError, transaction
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                EventCollaborator.objects.create(
                    event=event,
                    user=vendor,
                    role="vendor_read",
                    invited_by=event.planner,
                )

    def test_only_valid_roles_accepted(self, api_client, vendor, event):
        """Only 'co_planner' and 'vendor' roles are accepted."""
        # 'vendor' role works
        EventCollaborator.objects.create(
            event=event,
            user=vendor,
            role="vendor",
            invited_by=event.planner,
        )
        assert EventCollaborator.objects.filter(event=event, user=vendor).count() == 1
