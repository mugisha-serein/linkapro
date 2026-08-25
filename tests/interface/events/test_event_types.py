"""Tests for EventTypeConfig management and event type validation."""

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from interface.events.models import Event as DjangoEvent
from interface.events.models import EventTypeConfig
from interface.identity.models import User as DjangoUser

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin_user():
    return DjangoUser.objects.create_user(
        email="admin@test.com",
        password="testpass123",
        first_name="Admin",
        last_name="User",
        role="admin",
    )


@pytest.fixture
def planner_user():
    return DjangoUser.objects.create_user(
        email="planner@test.com",
        password="testpass123",
        first_name="Test",
        last_name="Planner",
        role="planner",
    )


@pytest.fixture
def seed_event_types():
    """Ensure the default event types exist."""
    for code, label in [("wedding", "Wedding"), ("travel", "Travel"), ("corporate", "Corporate")]:
        EventTypeConfig.objects.get_or_create(
            code=code, defaults={"label": label, "is_active": True}
        )


class TestEventTypeConfigListView:
    """GET /event-types/ — public, read-only for any authenticated user."""

    def test_list_active_types(self, planner_user, seed_event_types):
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-type-list")
        response = client.get(url)
        assert response.status_code == 200
        codes = {t["code"] for t in response.data}
        assert codes == {"wedding", "travel", "corporate"}

    def test_inactive_types_excluded(self, planner_user, seed_event_types):
        EventTypeConfig.objects.filter(code="travel").update(is_active=False)
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-type-list")
        response = client.get(url)
        assert response.status_code == 200
        codes = {t["code"] for t in response.data}
        assert "travel" not in codes

    def test_unauthenticated_returns_401(self):
        client = APIClient()
        url = reverse("event-type-list")
        response = client.get(url)
        assert response.status_code == 401


class TestEventTypeConfigCreate:
    """POST /event-types/ — admin only."""

    def test_admin_can_create_type(self, admin_user):
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-list")
        data = {"code": "festival", "label": "Festival"}
        response = client.post(url, data, format="json")
        assert response.status_code == 201
        assert response.data["code"] == "festival"
        assert response.data["label"] == "Festival"
        assert EventTypeConfig.objects.filter(code="festival").exists()

    def test_non_admin_cannot_create_type(self, planner_user):
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-type-list")
        data = {"code": "festival", "label": "Festival"}
        response = client.post(url, data, format="json")
        assert response.status_code == 403
        assert not EventTypeConfig.objects.filter(code="festival").exists()

    def test_duplicate_code_rejected(self, admin_user, seed_event_types):
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-list")
        data = {"code": "wedding", "label": "Another Wedding"}
        response = client.post(url, data, format="json")
        assert response.status_code == 400

    def test_missing_fields_rejected(self, admin_user):
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-list")
        response = client.post(url, {}, format="json")
        assert response.status_code == 400


class TestEventTypeConfigDetailView:
    """GET/PATCH/DELETE /event-types/<uuid>/ — admin only."""

    def test_admin_can_get_type(self, admin_user, seed_event_types):
        et = EventTypeConfig.objects.get(code="wedding")
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-detail", kwargs={"type_id": et.id})
        response = client.get(url)
        assert response.status_code == 200
        assert response.data["code"] == "wedding"

    def test_admin_can_update_label(self, admin_user, seed_event_types):
        et = EventTypeConfig.objects.get(code="wedding")
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-detail", kwargs={"type_id": et.id})
        response = client.patch(url, {"label": "Boda Ceremony"}, format="json")
        assert response.status_code == 200
        assert response.data["label"] == "Boda Ceremony"

    def test_admin_can_deactivate_type_with_no_active_events(self, admin_user, seed_event_types):
        et = EventTypeConfig.objects.get(code="travel")
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-detail", kwargs={"type_id": et.id})
        response = client.delete(url)
        assert response.status_code == 204
        et.refresh_from_db()
        assert et.is_active is False

    def test_cannot_deactivate_type_in_use(self, admin_user, planner_user, seed_event_types):
        et = EventTypeConfig.objects.get(code="wedding")
        DjangoEvent.objects.create(
            planner=planner_user,
            name="Wedding Event",
            event_type="wedding",
            event_date="2030-06-01",
        )
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-detail", kwargs={"type_id": et.id})
        response = client.delete(url)
        assert response.status_code == 400
        assert "in use" in response.data["error"].lower()

    def test_non_admin_cannot_update(self, planner_user, seed_event_types):
        et = EventTypeConfig.objects.get(code="wedding")
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-type-detail", kwargs={"type_id": et.id})
        response = client.patch(url, {"label": "Hacked"}, format="json")
        assert response.status_code == 403

    def test_non_admin_cannot_delete(self, planner_user, seed_event_types):
        et = EventTypeConfig.objects.get(code="wedding")
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-type-detail", kwargs={"type_id": et.id})
        response = client.delete(url)
        assert response.status_code == 403


class TestEventTypeConfigAdminListView:
    """GET /admin/event-types/ — admin only, returns all types including inactive."""

    def test_admin_sees_all_types(self, admin_user, seed_event_types):
        EventTypeConfig.objects.filter(code="travel").update(is_active=False)
        client = APIClient()
        client.force_authenticate(user=admin_user)
        url = reverse("event-type-admin-list")
        response = client.get(url)
        assert response.status_code == 200
        codes = {t["code"] for t in response.data}
        assert codes == {"wedding", "travel", "corporate"}

    def test_non_admin_rejected(self, planner_user):
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-type-admin-list")
        response = client.get(url)
        assert response.status_code == 403


class TestEventCreationWithDynamicTypes:
    """Ensure event creation validates against EventTypeConfig."""

    def test_create_event_with_valid_type(self, planner_user, seed_event_types):
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-list")
        data = {
            "name": "My Wedding",
            "event_type": "wedding",
            "event_date": "2030-09-10",
        }
        response = client.post(url, data, format="json")
        assert response.status_code == 201
        assert response.data["event_type"] == "wedding"

    def test_create_event_with_invalid_type_rejected(self, planner_user, seed_event_types):
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-list")
        data = {
            "name": "Bad Event",
            "event_type": "concert",
            "event_date": "2030-09-10",
        }
        response = client.post(url, data, format="json")
        assert response.status_code == 400
        # Domain validates event_type — error returned in response body.
        assert "concert" in str(response.data)

    def test_create_event_with_inactive_type_rejected(self, planner_user, seed_event_types):
        EventTypeConfig.objects.filter(code="travel").update(is_active=False)
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-list")
        data = {
            "name": "Travel Event",
            "event_type": "travel",
            "event_date": "2030-09-10",
        }
        response = client.post(url, data, format="json")
        assert response.status_code == 400

    def test_update_event_with_invalid_type_rejected(self, planner_user, seed_event_types):
        event = DjangoEvent.objects.create(
            planner=planner_user,
            name="Existing Event",
            event_type="wedding",
            event_date="2030-09-10",
        )
        client = APIClient()
        client.force_authenticate(user=planner_user)
        url = reverse("event-detail", kwargs={"event_id": event.id})
        data = {"event_type": "concert"}
        response = client.patch(url, data, format="json")
        assert response.status_code == 400


class TestOtherEventTypeHandling:
    """Verify the 'other' event type is handled correctly in both layers."""

    def test_other_type_not_in_active_event_type_configs(self):
        # "other" is not seeded as an active EventTypeConfig, so it does not
        # appear in the admin UI dropdown.  Existing DB rows with type='other'
        # are handled by the domain enum's OTHER member.
        active = EventTypeConfig.active_codes()
        assert "other" not in active

    def test_other_type_exists_in_domain_enum(self):
        """Regression: the domain enum MUST include OTHER because the database
        already contains events created via the clone view with type='other'.
        Without this member, _to_domain() crashes and the entire event
        listing returns 500."""
        from domain.events.event.value_objects import EventType
        assert EventType.OTHER.value == "other"
        assert EventType("other") is EventType.OTHER
