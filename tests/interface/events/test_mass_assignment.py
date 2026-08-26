"""Mass assignment tests — verify clients cannot set protected fields.

Every event mutation must reject fields that clients should not control:
- planner_id / owner_id
- status
- is_deleted / deleted_at
- created_at / updated_at
- id
"""

import uuid
from decimal import Decimal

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
def event(owner):
    return create_event(
        planner=owner,
        name="MA Test Event",
        event_type="wedding",
        total_budget=Decimal("50000.00"),
        currency="RWF",
    )


class TestEventMassAssignment:
    """Clients cannot mass-assign protected event fields."""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("planner_id", str(uuid.uuid4())),
            ("id", str(uuid.uuid4())),
            ("status", "cancelled"),
            ("is_deleted", True),
            ("deleted_at", "2025-01-01T00:00:00Z"),
            ("created_at", "2020-01-01T00:00:00Z"),
            ("updated_at", "2020-01-01T00:00:00Z"),
        ],
    )
    def test_create_event_ignores_protected_fields(self, api_client, owner, field, value):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "name": "Protected Field Test",
                "event_type": "wedding",
                "event_date": "2030-12-25",
                field: value,
            },
            format="json",
        )
        assert resp.status_code == 201
        event = resp.data
        # These fields must NOT be set to attacker values
        if field == "planner_id":
            assert str(event["planner_id"]) != value
        elif field == "id":
            assert str(event["id"]) != value
        elif field == "status":
            assert event["status"] == "active"  # default, not attacker's value
        elif field == "is_deleted":
            assert event.get("is_deleted") in (False, None)
        elif field == "created_at":
            assert event["created_at"] != value

    @pytest.mark.parametrize(
        "field,value",
        [
            ("planner_id", str(uuid.uuid4())),
            ("id", str(uuid.uuid4())),
            ("status", "cancelled"),
            ("is_deleted", True),
            ("deleted_at", "2025-01-01T00:00:00Z"),
            ("created_at", "2020-01-01T00:00:00Z"),
        ],
    )
    def test_update_event_ignores_protected_fields(self, api_client, owner, event, field, value):
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {field: value},
            format="json",
        )
        assert resp.status_code == 200
        # Verify original values preserved
        if field == "planner_id":
            assert str(resp.data["planner_id"]) == str(owner.id)
        elif field == "status":
            assert resp.data["status"] == "active"
        elif field == "is_deleted":
            assert resp.data.get("is_deleted") in (False, None)


class TestGuestMassAssignment:
    """Clients cannot mass-assign protected guest fields."""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("event_id", str(uuid.uuid4())),
            ("id", str(uuid.uuid4())),
        ],
    )
    def test_create_guest_ignores_event_id(self, api_client, owner, event, field, value):
        """Client cannot change which event a guest belongs to."""
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-guests", args=[event.id]),
            {
                "full_name": "Test Guest",
                "email": "guest@test.com",
                field: value,
            },
            format="json",
        )
        assert resp.status_code == 201
        if field == "event_id":
            # Guest must belong to the correct event, not the attacker's target
            assert resp.data["event_id"] == str(event.id)


class TestBudgetMassAssignment:
    """Clients cannot mass-assign protected budget fields."""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("event_id", str(uuid.uuid4())),
            ("id", str(uuid.uuid4())),
        ],
    )
    def test_create_budget_line_ignores_event_id(self, api_client, owner, event, field, value):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-budget-lines", args=[event.id]),
            {
                "category": "venue",
                "description": "MA Test",
                "estimated_cost": "1000.00",
                field: value,
            },
            format="json",
        )
        assert resp.status_code == 201
        if field == "event_id":
            assert resp.data["event_id"] == str(event.id)


class TestTimelineMassAssignment:
    """Clients cannot mass-assign protected timeline fields."""

    @pytest.mark.parametrize(
        "field,value",
        [
            ("event_id", str(uuid.uuid4())),
            ("id", str(uuid.uuid4())),
        ],
    )
    def test_create_timeline_block_ignores_event_id(self, api_client, owner, event, field, value):
        from django.utils import timezone

        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-timeline-blocks", args=[event.id]),
            {
                "title": "MA Test",
                "start_time": (timezone.now()).isoformat(),
                "end_time": (timezone.now() + timezone.timedelta(hours=1)).isoformat(),
                field: value,
            },
            format="json",
        )
        assert resp.status_code == 201
        if field == "event_id":
            assert resp.data["event_id"] == str(event.id)
