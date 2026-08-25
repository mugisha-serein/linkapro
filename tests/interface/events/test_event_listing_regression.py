"""Regression tests for the event listing API endpoint.

Bug context: GET /events/ returned 500 when the database contained an event
with event_type='other' because EventType('other') raised ValueError in
_to_domain(), killing the entire list comprehension.

These tests verify:
- Planner with existing events receives them via API
- Planner with no events receives empty list
- Planner receives only own events (IDOR protection)
- Another planner's events are not returned
- Soft-deleted events are excluded from listing
- EventStatus maps correctly in API response
- EventType maps correctly in API response (including 'other')
- API response has expected structure (flat array of objects)
- Frontend/API contract matches (all required fields present)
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


# ---------------------------------------------------------------------------
# Planner receives own events
# ---------------------------------------------------------------------------


class TestPlannerReceivesOwnEvents:
    def test_planner_with_events_receives_them(self, api_client):
        planner = create_user(role="planner")
        create_event(planner=planner, name="Wedding", event_type="wedding")
        create_event(planner=planner, name="Birthday", event_type="other")

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))

        assert response.status_code == 200
        assert len(response.data) == 2
        names = {e["name"] for e in response.data}
        assert names == {"Wedding", "Birthday"}

    def test_planner_with_no_events_receives_empty_list(self, api_client):
        planner = create_user(role="planner")

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))

        assert response.status_code == 200
        assert response.data == []


# ---------------------------------------------------------------------------
# Planner isolation (IDOR protection)
# ---------------------------------------------------------------------------


class TestPlannerIsolation:
    def test_planner_does_not_see_other_planners_events(self, api_client):
        planner_a = create_user(role="planner")
        planner_b = create_user(role="planner")
        create_event(planner=planner_a, name="A's Event")
        create_event(planner=planner_b, name="B's Event")

        api_client.force_authenticate(user=planner_a)
        response = api_client.get(reverse("event-list"))

        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["name"] == "A's Event"

    def test_each_planner_sees_only_own_events(self, api_client):
        planner_a = create_user(role="planner")
        planner_b = create_user(role="planner")
        create_event(planner=planner_a, name="A1")
        create_event(planner=planner_a, name="A2")
        create_event(planner=planner_b, name="B1")

        for planner, expected_names in [
            (planner_a, {"A1", "A2"}),
            (planner_b, {"B1"}),
        ]:
            api_client.force_authenticate(user=planner)
            response = api_client.get(reverse("event-list"))
            names = {e["name"] for e in response.data}
            assert names == expected_names

    def test_injected_planner_id_query_param_ignored(self, api_client):
        """Planner A tries to fetch Planner B's events via ?planner_id=B."""
        planner_a = create_user(role="planner")
        planner_b = create_user(role="planner")
        create_event(planner=planner_a, name="A's Event")
        create_event(planner=planner_b, name="B's Event")

        api_client.force_authenticate(user=planner_a)
        response = api_client.get(
            reverse("event-list") + f"?planner_id={planner_b.id}"
        )

        assert response.status_code == 200
        # Must only see A's events — planner_id param is ignored
        names = {e["name"] for e in response.data}
        assert names == {"A's Event"}


# ---------------------------------------------------------------------------
# Soft-delete policy
# ---------------------------------------------------------------------------


class TestSoftDeletePolicy:
    def test_deleted_events_excluded_from_listing(self, api_client):
        planner = create_user(role="planner")
        active = create_event(planner=planner, name="Active")
        deleted = create_event(planner=planner, name="Deleted")
        deleted.is_deleted = True
        deleted.save()

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))

        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["name"] == "Active"


# ---------------------------------------------------------------------------
# EventStatus mapping
# ---------------------------------------------------------------------------


class TestEventStatusMapping:
    def test_draft_status_in_response(self, api_client):
        planner = create_user(role="planner")
        event = create_event(planner=planner)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        assert response.status_code == 200
        assert response.data["status"] == "draft"

    def test_all_valid_statuses_map_correctly(self, api_client):
        planner = create_user(role="planner")
        for status in ("draft", "active", "completed", "archived", "cancelled"):
            event = create_event(
                planner=planner, name=f"Event {status}"
            )
            DjangoEvent = type(event)
            DjangoEvent.objects.filter(id=event.id).update(status=status)

            api_client.force_authenticate(user=planner)
            response = api_client.get(reverse("event-detail", args=[event.id]))
            assert response.data["status"] == status


# ---------------------------------------------------------------------------
# EventType mapping
# ---------------------------------------------------------------------------


class TestEventTypeMapping:
    def test_wedding_type_in_response(self, api_client):
        planner = create_user(role="planner")
        event = create_event(planner=planner, event_type="wedding")

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        assert response.data["event_type"] == "wedding"

    def test_other_type_in_response(self, api_client):
        """Regression: 'other' event type must appear in API response."""
        planner = create_user(role="planner")
        event = create_event(planner=planner, event_type="other")

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        assert response.data["event_type"] == "other"

    def test_all_event_types_survive_listing(self, api_client):
        """Regression: listing with mixed event types must not crash."""
        planner = create_user(role="planner")
        for et in ("wedding", "travel", "corporate", "other"):
            create_event(planner=planner, name=f"Event {et}", event_type=et)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))

        assert response.status_code == 200
        assert len(response.data) == 4
        types = {e["event_type"] for e in response.data}
        assert types == {"wedding", "travel", "corporate", "other"}


# ---------------------------------------------------------------------------
# Response structure & frontend/API contract
# ---------------------------------------------------------------------------


class TestResponseStructure:
    def test_list_returns_flat_array(self, api_client):
        planner = create_user(role="planner")
        create_event(planner=planner)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-list"))

        assert isinstance(response.data, list)

    def test_response_contains_all_required_fields(self, api_client):
        """Every field the frontend EventDTO type expects must be present."""
        planner = create_user(role="planner")
        event = create_event(planner=planner)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        expected_fields = {
            "id",
            "planner_id",
            "name",
            "event_type",
            "event_date",
            "venue",
            "country",
            "currency",
            "expected_guests",
            "total_budget",
            "status",
            "created_at",
            "updated_at",
            "vendors_count",
            "progress_percent",
        }
        assert expected_fields.issubset(set(response.data.keys()))

    def test_id_is_uuid_string(self, api_client):
        planner = create_user(role="planner")
        event = create_event(planner=planner)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        assert isinstance(response.data["id"], str)
        uuid.UUID(response.data["id"])  # Should not raise

    def test_planner_id_is_uuid_string(self, api_client):
        planner = create_user(role="planner")
        event = create_event(planner=planner)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        assert isinstance(response.data["planner_id"], str)
        uuid.UUID(response.data["planner_id"])

    def test_total_budget_is_string_not_float(self, api_client):
        """Decimal budget must be serialized as string, not float."""
        planner = create_user(role="planner")
        event = create_event(planner=planner, total_budget=5000.00)

        api_client.force_authenticate(user=planner)
        response = api_client.get(reverse("event-detail", args=[event.id]))

        assert isinstance(response.data["total_budget"], str)
        assert response.data["total_budget"] == "5000.00"

    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.get(reverse("event-list"))
        assert response.status_code == 401
