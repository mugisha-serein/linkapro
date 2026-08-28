"""Event update tests — PATCH endpoint behavior and domain validation.

Tests exercise the real Interface → Application → Domain flow.
"""

import uuid
from decimal import Decimal

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from application.events.shared.authorization import AuthorizationError
from domain.events.event.errors import (
    InvalidEventDate,
    InvalidEventDetails,
    UnauthorizedMutation,
)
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
    return create_event(planner=planner, name="Original Name", status="active")


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


class TestUpdateEventHappyPath:
    def test_update_name(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "New Name"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "New Name"

    def test_update_venue(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"venue": "New Venue"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["venue"] == "New Venue"

    def test_update_event_date(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_date": "2027-06-15"},
            format="json",
        )
        assert response.status_code == 200

    def test_update_expected_guests(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"expected_guests": 500},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["expected_guests"] == 500

    def test_update_total_budget(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"total_budget": "25000.00"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["total_budget"] == "25000.00"

    def test_update_currency(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"currency": "USD"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["currency"] == "USD"

    def test_update_country(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"country": "Kenya"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["country"] == "Kenya"

    def test_partial_update_preserves_other_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Updated"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "Updated"
        assert response.data["event_type"] == "wedding"


# ---------------------------------------------------------------------------
# Validation failures
# ---------------------------------------------------------------------------


class TestUpdateEventValidation:
    def test_name_too_long_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "x" * 201},
            format="json",
        )
        assert response.status_code == 400

    def test_invalid_event_type_returns_400(self, api_client, planner, event):
        """When EventTypeConfig entries exist, unknown types are rejected."""
        from interface.events.models import EventTypeConfig
        # Create an active event type so the validator checks against the DB
        EventTypeConfig.objects.create(code="wedding", label="Wedding", is_active=True)
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_type": "nonexistent"},
            format="json",
        )
        assert response.status_code == 400

    def test_negative_guests_returns_400(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"expected_guests": -5},
            format="json",
        )
        assert response.status_code == 400


# ---------------------------------------------------------------------------
# Domain state guards
# ---------------------------------------------------------------------------


class TestUpdateEventDomainGuards:
    def test_cannot_update_archived_event(self, api_client, planner):
        event = create_event(planner=planner, status="archived")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        # IsEventOwner returns 403 for non-writable events, or 400 from domain
        assert response.status_code in (400, 403)

    def test_cannot_update_cancelled_event(self, api_client, planner):
        event = create_event(planner=planner, status="cancelled")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        assert response.status_code in (400, 403)

    def test_cannot_update_deleted_event(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        event.refresh_from_db()
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        # Deleted event may be 404 (IsEventOwner writable check) or 400 (domain)
        assert response.status_code in (400, 403, 404)


# ---------------------------------------------------------------------------
# Ownership enforcement
# ---------------------------------------------------------------------------


class TestUpdateEventOwnership:
    def test_cannot_update_other_users_event(self, api_client, planner, event):
        other_user = create_user(role="planner")
        api_client.force_authenticate(user=other_user)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert response.status_code == 404
        event.refresh_from_db()
        assert event.name == "Original Name"


# ---------------------------------------------------------------------------
# Human-readable error messages
# ---------------------------------------------------------------------------


class TestUpdateEventErrorMessages:
    """Backend must return human-readable error messages."""

    def test_invalid_name_error_is_human_readable(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "x" * 201},
            format="json",
        )
        assert response.status_code == 400
        # Error must have a message key with human-readable text
        assert "message" in response.data
        assert isinstance(response.data["message"], str)
        assert len(response.data["message"]) > 0

    def test_invalid_event_type_error_is_human_readable(self, api_client, planner, event):
        from interface.events.models import EventTypeConfig
        EventTypeConfig.objects.create(code="wedding", label="Wedding", is_active=True)
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_type": "nonexistent"},
            format="json",
        )
        assert response.status_code == 400
        assert "message" in response.data

    def test_past_date_error_is_human_readable(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_date": "2020-01-01"},
            format="json",
        )
        assert response.status_code == 400
        assert "message" in response.data
        # Should mention the past date issue
        assert "past" in response.data["message"].lower() or "date" in response.data["message"].lower()

    def test_negative_guests_error_is_human_readable(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"expected_guests": -5},
            format="json",
        )
        assert response.status_code == 400
        assert "message" in response.data

    def test_negative_budget_error_is_human_readable(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"total_budget": "-1000.00"},
            format="json",
        )
        assert response.status_code == 400
        assert "message" in response.data

    def test_error_response_has_code_field(self, api_client, planner, event):
        """Error response must include a code for programmatic handling."""
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "x" * 201},
            format="json",
        )
        assert response.status_code == 400
        assert "code" in response.data
        assert response.data["code"] == "validation_error"


# ---------------------------------------------------------------------------
# Atomicity — failed validation must not mutate database
# ---------------------------------------------------------------------------


class TestUpdateEventAtomicity:
    """If ANY field is invalid, the event must NOT be saved partially."""

    def test_invalid_name_does_not_change_other_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "x" * 201, "venue": "New Venue"},
            format="json",
        )
        assert response.status_code == 400
        event.refresh_from_db()
        # Neither name nor venue should have changed
        assert event.name == "Original Name"
        assert event.venue == "Test Venue"

    def test_invalid_event_type_does_not_change_name(self, api_client, planner, event):
        from interface.events.models import EventTypeConfig
        EventTypeConfig.objects.create(code="wedding", label="Wedding", is_active=True)
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_type": "nonexistent", "name": "Should Not Save"},
            format="json",
        )
        assert response.status_code == 400
        event.refresh_from_db()
        assert event.name == "Original Name"

    def test_past_date_does_not_change_venue(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"event_date": "2020-01-01", "venue": "New Venue"},
            format="json",
        )
        assert response.status_code == 400
        event.refresh_from_db()
        assert event.venue == "Test Venue"

    def test_successful_update_persists_all_fields(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {
                "name": "Fully Updated",
                "venue": "New Venue",
                "expected_guests": 200,
                "total_budget": "50000.00",
            },
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "Fully Updated"
        assert response.data["venue"] == "New Venue"
        assert response.data["expected_guests"] == 200
        assert response.data["total_budget"] == "50000.00"


# ---------------------------------------------------------------------------
# Protected fields — cannot be changed via client input
# ---------------------------------------------------------------------------


class TestUpdateEventProtectedFields:
    """Protected fields must be rejected by the serializer."""

    def test_cannot_set_planner_id(self, api_client, planner, event):
        other = create_user(role="planner")
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"planner_id": str(other.id)},
            format="json",
        )
        # Should be rejected (400 or ignored)
        assert response.status_code in (400, 200)
        event.refresh_from_db()
        assert str(event.planner_id) == str(planner.id)

    def test_cannot_set_status(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"status": "cancelled"},
            format="json",
        )
        # Status should not change via PATCH
        event.refresh_from_db()
        assert event.status == "active"

    def test_cannot_set_is_deleted(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"is_deleted": True},
            format="json",
        )
        event.refresh_from_db()
        assert event.is_deleted is False


# ---------------------------------------------------------------------------
# Authorization — co-planner can edit, vendor cannot
# ---------------------------------------------------------------------------


class TestUpdateEventAuthorization:
    """Edit authorization follows the collaboration policy."""

    def test_unauthenticated_user_rejected(self, api_client, event):
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert response.status_code in (401, 403)

    def test_non_owner_non_collaborator_rejected(self, api_client, event):
        other = create_user(role="planner")
        api_client.force_authenticate(user=other)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert response.status_code == 404
        event.refresh_from_db()
        assert event.name == "Original Name"

    def test_owner_can_edit(self, api_client, planner, event):
        api_client.force_authenticate(user=planner)
        response = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Owner Edit"},
            format="json",
        )
        assert response.status_code == 200
        assert response.data["name"] == "Owner Edit"

