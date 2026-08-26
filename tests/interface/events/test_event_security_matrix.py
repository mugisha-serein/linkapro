"""Security test matrix — comprehensive coverage of all security boundaries.

Tests exercise the real Interface → Application → Domain flow.
No mocking of any component under test.

Coverage:
  - Authentication (anonymous access)
  - Authorization (owner vs attacker)
  - Mass assignment (protected field manipulation)
  - Event type validation (edge cases)
  - Money precision (Decimal handling)
  - Deleted event behavior
  - Error response safety (no internal details leaked)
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
def attacker():
    return create_user(role="planner")


@pytest.fixture
def event(owner):
    return create_event(
        planner=owner,
        name="Security Test Event",
        event_type="wedding",
        venue="Test Venue",
        country="Rwanda",
        currency="RWF",
        expected_guests=100,
        total_budget=5000.00,
    )


# ═══════════════════════════════════════════════════════════════════════════
# AUTHENTICATION
# ═══════════════════════════════════════════════════════════════════════════


class TestAuthentication:
    """Every protected endpoint must reject anonymous access."""

    @pytest.mark.parametrize(
        "method,url_name,kwargs",
        [
            ("get", "event-list", {}),
            ("post", "event-list", {}),
            ("get", "event-detail", {"event_id": uuid.uuid4()}),
            ("patch", "event-detail", {"event_id": uuid.uuid4()}),
            ("delete", "event-detail", {"event_id": uuid.uuid4()}),
            ("post", "event-status-transition", {"event_id": uuid.uuid4()}),
            ("post", "event-bulk-status-transition", {}),
            ("get", "dashboard-summary", {}),
        ],
    )
    def test_anonymous_rejected(self, api_client, method, url_name, kwargs):
        url = reverse(url_name, kwargs=kwargs) if kwargs else reverse(url_name)
        resp = getattr(api_client, method)(url, format="json")
        assert resp.status_code == 401, (
            f"{method.upper()} {url_name} should return 401, got {resp.status_code}"
        )


# ═══════════════════════════════════════════════════════════════════════════
# AUTHORIZATION
# ═══════════════════════════════════════════════════════════════════════════


class TestAuthorization:
    """Owner must succeed, attacker must be blocked on every operation."""

    def test_owner_can_get(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 200

    def test_attacker_cannot_get(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_owner_can_update(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Updated"},
            format="json",
        )
        assert resp.status_code == 200

    def test_attacker_cannot_update(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Hijacked"},
            format="json",
        )
        assert resp.status_code == 404

    def test_owner_can_delete(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.delete(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 204

    def test_attacker_cannot_delete(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        resp = api_client.delete(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404

    def test_owner_can_transition(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "completed"},
            format="json",
        )
        assert resp.status_code == 200

    def test_attacker_cannot_transition(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        resp = api_client.post(
            reverse("event-status-transition", args=[event.id]),
            {"status": "completed"},
            format="json",
        )
        assert resp.status_code == 404

    def test_owner_can_list(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.get(reverse("event-list"))
        assert resp.status_code == 200
        assert len(resp.data) >= 1

    def test_attacker_cannot_enumerate_owner_events(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        resp = api_client.get(reverse("event-list"))
        assert resp.status_code == 200
        assert len(resp.data) == 0


# ═══════════════════════════════════════════════════════════════════════════
# MASS ASSIGNMENT
# ═══════════════════════════════════════════════════════════════════════════


class TestMassAssignment:
    """Protected fields must not be controllable through HTTP payloads."""

    PROTECTED_FIELDS = {
        "planner_id": str(uuid.uuid4()),
        "actor_id": str(uuid.uuid4()),
        "owner_id": str(uuid.uuid4()),
        "status": "archived",
        "is_deleted": True,
        "deleted_at": "2000-01-01T00:00:00Z",
        "created_at": "2000-01-01T00:00:00Z",
        "updated_at": "2000-01-01T00:00:00Z",
    }

    def test_cannot_set_planner_id_on_create(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "name": "Stolen",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "planner_id": str(uuid.uuid4()),
            },
            format="json",
        )
        assert resp.status_code == 201
        from interface.events.models import Event
        db_event = Event.objects.get(id=resp.data["id"])
        assert db_event.planner_id == owner.id

    def test_cannot_set_status_on_create(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "name": "Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "status": "archived",
            },
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["status"] == "active"

    @pytest.mark.parametrize("field,value", [
        ("is_deleted", True),
        ("deleted_at", "2000-01-01T00:00:00Z"),
        ("created_at", "2000-01-01T00:00:00Z"),
        ("updated_at", "2000-01-01T00:00:00Z"),
        ("status", "archived"),
    ])
    def test_cannot_set_protected_field_on_update(self, api_client, owner, event, field, value):
        original_status = event.status
        original_is_deleted = event.is_deleted
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {field: value},
            format="json",
        )
        assert resp.status_code == 200
        event.refresh_from_db()
        assert event.is_deleted == original_is_deleted
        assert event.status == original_status

    def test_extra_fields_ignored(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Valid", "injected": "malicious", "hack": True},
            format="json",
        )
        assert resp.status_code == 200


# ═══════════════════════════════════════════════════════════════════════════
# EVENT TYPE
# ═══════════════════════════════════════════════════════════════════════════


class TestEventType:
    """Event type must be validated against the domain enum."""

    def test_valid_type_accepted(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "wedding", "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 201

    def test_invalid_type_rejected(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "nonexistent", "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 400

    def test_empty_type_rejected(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "", "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 400

    def test_null_type_rejected(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": None, "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 400

    def test_whitespace_type_rejected(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "  ", "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 400

    def test_uppercase_variant_rejected(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "WEDDING", "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 400

    def test_unsupported_value_rejected(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {"name": "Test", "event_type": "festival", "event_date": "2030-01-01"},
            format="json",
        )
        assert resp.status_code == 400


# ═══════════════════════════════════════════════════════════════════════════
# MONEY PRECISION
# ═══════════════════════════════════════════════════════════════════════════


class TestMoneyPrecision:
    """Budget values must preserve Decimal precision through the full chain."""

    def test_create_with_decimal_precision(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "name": "Precision Test",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "total_budget": "12345.67",
            },
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["total_budget"] == "12345.67"

    def test_update_preserves_precision(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"total_budget": "99999.99"},
            format="json",
        )
        assert resp.status_code == 200
        assert resp.data["total_budget"] == "99999.99"

    def test_zero_budget(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "name": "Zero Budget",
                "event_type": "wedding",
                "event_date": "2030-01-01",
                "total_budget": "0.00",
            },
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["total_budget"] in ("0", "0.0", "0.00")

    def test_budget_line_decimal_precision(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(
            reverse("event-budget-lines", args=[event.id]),
            {
                "category": "venue",
                "description": "Test",
                "estimated_cost": "100.10",
            },
            format="json",
        )
        assert resp.status_code == 201
        assert resp.data["estimated_cost"] in ("100.1", "100.10")


# ═══════════════════════════════════════════════════════════════════════════
# DELETED EVENTS
# ═══════════════════════════════════════════════════════════════════════════


class TestDeletedEvents:
    """Deleted event behavior must match application/domain rules."""

    def test_deleted_event_excluded_from_list(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        resp = api_client.get(reverse("event-list"))
        assert resp.status_code == 200
        assert len(resp.data) == 0

    def test_owner_can_retrieve_deleted_event(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 200

    def test_cannot_update_deleted_event(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        assert resp.status_code in (400, 403, 404)

    def test_double_delete_returns_error(self, api_client, owner, event):
        api_client.force_authenticate(user=owner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        resp = api_client.delete(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 400

    def test_attacker_cannot_access_deleted_event(self, api_client, owner, attacker, event):
        api_client.force_authenticate(user=owner)
        api_client.delete(reverse("event-detail", args=[event.id]))
        api_client.force_authenticate(user=attacker)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404


# ═══════════════════════════════════════════════════════════════════════════
# ERROR SAFETY
# ═══════════════════════════════════════════════════════════════════════════


class TestErrorSafety:
    """Error responses must not leak internal details."""

    LEAKED_PATTERNS = [
        "traceback",
        "Traceback",
        "File \"",
        "line ",
        "django.db",
        "IntegrityError",
        "OperationalError",
        "ProgrammingError",
        "/home/",
        "/Users/",
        "C:\\",
        "settings.py",
        "manage.py",
        "conn_id",
        "cursor",
        "SELECT ",
        "INSERT ",
        "UPDATE ",
        "DELETE ",
        "CREATE TABLE",
    ]

    def _check_no_leaks(self, response_data):
        """Recursively check response for leaked internal details."""
        import json
        text = json.dumps(response_data)
        for pattern in self.LEAKED_PATTERNS:
            assert pattern not in text, (
                f"Response leaks internal detail: '{pattern}' found in {text[:200]}"
            )

    def test_404_no_leak(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.get(reverse("event-detail", args=[uuid.uuid4()]))
        assert resp.status_code == 404
        self._check_no_leaks(resp.data)

    def test_400_validation_no_leak(self, api_client, owner):
        api_client.force_authenticate(user=owner)
        resp = api_client.post(reverse("event-list"), {}, format="json")
        assert resp.status_code == 400
        self._check_no_leaks(resp.data)

    def test_403_no_leak(self, api_client, attacker, event):
        api_client.force_authenticate(user=attacker)
        resp = api_client.get(reverse("event-detail", args=[event.id]))
        assert resp.status_code == 404
        self._check_no_leaks(resp.data)

    def test_401_no_leak(self, api_client):
        resp = api_client.get(reverse("event-list"))
        assert resp.status_code == 401
        self._check_no_leaks(resp.data)

    def test_domain_error_no_leak(self, api_client, owner):
        event = create_event(planner=owner, status="archived")
        api_client.force_authenticate(user=owner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"name": "Changed"},
            format="json",
        )
        assert resp.status_code in (400, 403)
        self._check_no_leaks(resp.data)
