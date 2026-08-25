"""Cross-event access tests — IDOR prevention for child resources.

A child resource (budget, checklist, guest, timeline, collaborator) belonging
to event A must NOT be accessible through event B's URL.
"""

import uuid
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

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


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def owner():
    return create_user(role="planner")


@pytest.fixture
def other_owner():
    return create_user(role="planner")


@pytest.fixture
def event_a(owner):
    return create_event(
        planner=owner,
        name="Event A",
        event_type="wedding",
        total_budget=Decimal("50000.00"),
        currency="RWF",
    )


@pytest.fixture
def event_b(other_owner):
    return create_event(
        planner=other_owner,
        name="Event B",
        event_type="corporate",
        total_budget=Decimal("30000.00"),
        currency="USD",
    )


class TestBudgetCrossEvent:
    """Budget lines from event A must not be accessible through event B."""

    def test_list_budget_lines_cross_event_returns_empty(self, api_client, other_owner, event_a, event_b):
        """Listing budget lines for event B should not show event A's lines."""
        bl = create_budget_line(event=event_a, category="venue", description="A's line", estimated_cost=1000)
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("event-budget-lines", args=[event_b.id]))
        assert resp.status_code == 200
        line_ids = [str(l["id"]) for l in resp.data]
        assert str(bl.id) not in line_ids

    def test_cross_event_budget_update_rejected(self, api_client, other_owner, event_a, event_b):
        """Updating event A's budget line by non-owner should fail."""
        bl = create_budget_line(event=event_a, category="venue", description="A's line", estimated_cost=1000)
        api_client.force_authenticate(user=other_owner)
        # Budget line detail URL only takes line_id, not event_id
        resp = api_client.patch(
            reverse("budget-line-detail", args=[bl.id]),
            {"description": "Hacked"},
            format="json",
        )
        # Should fail — either 403 (not owner) or 400 (authorization)
        assert resp.status_code in (400, 403, 404)


class TestChecklistCrossEvent:
    """Checklists from event A must not be accessible through event B."""

    def test_list_checklists_cross_event_returns_empty(self, api_client, other_owner, event_a, event_b):
        cl = create_checklist(event=event_a, name="A's checklist")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("event-checklists", args=[event_b.id]))
        assert resp.status_code == 200
        checklist_ids = [str(c["id"]) for c in resp.data]
        assert str(cl.id) not in checklist_ids


class TestGuestCrossEvent:
    """Guests from event A must not be accessible through event B."""

    def test_list_guests_cross_event_returns_empty(self, api_client, other_owner, event_a, event_b):
        g = create_guest(event=event_a, full_name="A's Guest", email="a@guest.com")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("event-guests", args=[event_b.id]))
        assert resp.status_code == 200
        guest_ids = [str(gg["id"]) for gg in resp.data]
        assert str(g.id) not in guest_ids

    def test_cross_event_guest_update_rejected(self, api_client, other_owner, event_a):
        g = create_guest(event=event_a, full_name="A's Guest", email="a@guest.com")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.patch(
            reverse("guest-detail", args=[g.id]),
            {"full_name": "Hacked"},
            format="json",
        )
        assert resp.status_code in (400, 403, 404)


class TestTimelineCrossEvent:
    """Timeline blocks from event A must not be accessible through event B."""

    def test_list_timeline_cross_event_returns_empty(self, api_client, other_owner, event_a, event_b):
        tb = create_timeline_block(event=event_a, title="A's Block")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("event-timeline-blocks", args=[event_b.id]))
        assert resp.status_code == 200
        block_ids = [str(b["id"]) for b in resp.data]
        assert str(tb.id) not in block_ids

    def test_cross_event_timeline_update_rejected(self, api_client, other_owner, event_a):
        tb = create_timeline_block(event=event_a, title="A's Block")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.patch(
            reverse("timeline-block-detail", args=[tb.id]),
            {"title": "Hacked"},
            format="json",
        )
        assert resp.status_code in (400, 403, 404)


class TestCrossOwnerAccess:
    """Owner A's events must not be visible to Owner B."""

    def test_other_owner_cannot_see_event(self, api_client, other_owner, event_a):
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("event-detail", args=[event_a.id]))
        assert resp.status_code in (403, 404)  # 404 if filtered at query level

    def test_other_owner_cannot_update_event(self, api_client, other_owner, event_a):
        api_client.force_authenticate(user=other_owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event_a.id]),
            {"name": "Hacked"},
            format="json",
        )
        assert resp.status_code in (403, 404)

    def test_other_owner_cannot_delete_event(self, api_client, other_owner, event_a):
        api_client.force_authenticate(user=other_owner)
        resp = api_client.delete(reverse("event-detail", args=[event_a.id]))
        assert resp.status_code in (403, 404)


class TestGuestOwnerCrossEvent:
    """Guest details from event A must not be accessible through event B."""

    def test_cross_event_guest_detail_rejected(self, api_client, other_owner, event_a):
        g = create_guest(event=event_a, full_name="A's Guest", email="a@guest.com")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("guest-detail", args=[g.id]))
        assert resp.status_code in (403, 404)

    def test_cross_event_timeline_detail_rejected(self, api_client, other_owner, event_a):
        tb = create_timeline_block(event=event_a, title="A's Block")
        api_client.force_authenticate(user=other_owner)
        resp = api_client.get(reverse("timeline-block-detail", args=[tb.id]))
        assert resp.status_code in (403, 404)
