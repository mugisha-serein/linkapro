"""Tests for status filter, bulk status transition, vendor portal, and currency."""

import uuid

import pytest
from django.db import IntegrityError
from django.urls import reverse
from rest_framework.test import APIClient

from interface.events.models import (
    Event,
    EventCollaborator,
    NotificationPreference,
)
from interface.identity.models import User
from interface.vendors.models import VendorProfile

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return User.objects.create_user(
        email="planner@test.com",
        password="testpass123",
        role="planner",
    )


@pytest.fixture
def vendor_user():
    return User.objects.create_user(
        email="vendor@test.com",
        password="testpass123",
        role="vendor",
    )


@pytest.fixture
def vendor_profile(vendor_user):
    return VendorProfile.objects.create(
        user=vendor_user,
        business_name="Test Photography",
        category="photography",
        service_area="Kigali",
        status=VendorProfile.Status.APPROVED,
    )


@pytest.fixture
def make_event():
    """Factory for creating events."""

    def _create(planner, **kwargs):
        defaults = {
            "name": f"Event {uuid.uuid4().hex[:8]}",
            "event_type": "wedding",
            "event_date": "2026-12-25",
            "country": "Rwanda",
            "currency": "RWF",
            "status": "draft",
        }
        defaults.update(kwargs)
        return Event.objects.create(planner=planner, **defaults)

    return _create


# ---------------------------------------------------------------------------
# Event Status Filter
# ---------------------------------------------------------------------------
class TestEventStatusFilter:
    def test_filter_by_single_status(self, api_client, planner, make_event):
        make_event(planner, name="Draft 1", status="draft")
        make_event(planner, name="Active 1", status="active")
        make_event(planner, name="Draft 2", status="draft")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=draft")

        assert resp.status_code == 200
        assert len(resp.data) == 2
        assert all(e["status"] == "draft" for e in resp.data)

    def test_filter_by_multiple_statuses(self, api_client, planner, make_event):
        make_event(planner, name="Draft 1", status="draft")
        make_event(planner, name="Active 1", status="active")
        make_event(planner, name="Completed 1", status="completed")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=draft,active")

        assert resp.status_code == 200
        assert len(resp.data) == 2
        assert {e["status"] for e in resp.data} == {"draft", "active"}

    def test_no_filter_returns_all(self, api_client, planner, make_event):
        make_event(planner, status="draft")
        make_event(planner, status="active")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list"))

        assert resp.status_code == 200
        assert len(resp.data) == 2

    def test_invalid_status_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=bogus")

        assert resp.status_code == 400
        assert "Invalid status filter" in resp.data["status"]

    def test_filter_excludes_deleted(self, api_client, planner, make_event):
        make_event(planner, status="draft")
        e = make_event(planner, status="active")
        e.is_deleted = True
        e.save()

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=active")

        assert resp.status_code == 200
        assert len(resp.data) == 0


# ---------------------------------------------------------------------------
# Bulk Status Transition
# ---------------------------------------------------------------------------
class TestBulkStatusTransition:
    def test_bulk_archive(self, api_client, planner, make_event):
        e1 = make_event(planner, name="E1", status="completed")
        e2 = make_event(planner, name="E2", status="completed")

        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e1.id), str(e2.id)], "status": "archived"},
            format="json",
        )

        assert resp.status_code == 200
        assert len(resp.data["succeeded"]) == 2
        assert len(resp.data["failed"]) == 0
        assert Event.objects.get(id=e1.id).status == "archived"
        assert Event.objects.get(id=e2.id).status == "archived"

    def test_bulk_with_invalid_transition(self, api_client, planner, make_event):
        e1 = make_event(planner, name="E1", status="draft")
        e2 = make_event(planner, name="E2", status="completed")

        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e1.id), str(e2.id)], "status": "archived"},
            format="json",
        )

        assert resp.status_code == 200
        assert str(e2.id) in resp.data["succeeded"]
        failed_ids = [f["id"] for f in resp.data["failed"]]
        assert str(e1.id) in failed_ids

    def test_bulk_not_found_events(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(uuid.uuid4())], "status": "active"},
            format="json",
        )

        assert resp.status_code == 200
        assert len(resp.data["succeeded"]) == 0
        assert len(resp.data["failed"]) == 1
        assert "not found" in resp.data["failed"][0]["error"].lower()

    def test_bulk_missing_fields(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"), {}, format="json"
        )
        assert resp.status_code == 400

    def test_bulk_invalid_status(self, api_client, planner, make_event):
        e = make_event(planner, status="draft")
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e.id)], "status": "bogus"},
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Vendor Portal
# ---------------------------------------------------------------------------
class TestVendorPortal:
    def test_list_assigned_events(
        self, api_client, planner, vendor_user, vendor_profile, make_event
    ):
        event = make_event(planner, name="Wedding B", status="active")
        EventCollaborator.objects.create(
            event=event,
            user=vendor_user,
            role=EventCollaborator.Role.VENDOR_READ,
            vendor_profile=vendor_profile,
            invited_by=planner,
        )

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(reverse("vendor-portal-events"))

        assert resp.status_code == 200
        assert resp.data["count"] == 1
        assert resp.data["results"][0]["name"] == "Wedding B"

    def test_list_excludes_non_collaboration_events(
        self, api_client, planner, vendor_user, make_event
    ):
        make_event(planner, name="Private", status="active")

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(reverse("vendor-portal-events"))

        assert resp.status_code == 200
        assert resp.data["count"] == 0

    def test_detail_with_access(
        self, api_client, planner, vendor_user, vendor_profile, make_event
    ):
        event = make_event(planner, name="Wedding C", status="active")
        EventCollaborator.objects.create(
            event=event,
            user=vendor_user,
            role=EventCollaborator.Role.VENDOR_READ,
            vendor_profile=vendor_profile,
            invited_by=planner,
        )

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )

        assert resp.status_code == 200
        assert resp.data["name"] == "Wedding C"
        assert "currency" in resp.data

    def test_detail_without_access(
        self, api_client, vendor_user, planner, make_event
    ):
        event = make_event(planner, name="Secret", status="active")

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )
        assert resp.status_code == 404

    def test_pagination(
        self, api_client, planner, vendor_user, vendor_profile, make_event
    ):
        for i in range(5):
            event = make_event(planner, name=f"Event {i}", status="active")
            EventCollaborator.objects.create(
                event=event,
                user=vendor_user,
                role=EventCollaborator.Role.VENDOR_READ,
                vendor_profile=vendor_profile,
                invited_by=planner,
            )

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(
            reverse("vendor-portal-events") + "?page=1&page_size=2"
        )

        assert resp.status_code == 200
        assert resp.data["count"] == 5
        assert resp.data["page"] == 1
        assert resp.data["page_size"] == 2
        assert len(resp.data["results"]) == 2
        assert resp.data["total_pages"] == 3


# ---------------------------------------------------------------------------
# Currency Support
# ---------------------------------------------------------------------------
class TestCurrencySupport:
    def test_event_has_currency(self, api_client, planner, make_event):
        event = make_event(planner, currency="USD")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-detail", args=[event.id]))

        assert resp.status_code == 200
        assert resp.data["currency"] == "USD"

    def test_event_defaults_to_rwf(self, api_client, planner, make_event):
        event = make_event(planner)

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-detail", args=[event.id]))

        assert resp.status_code == 200
        assert resp.data["currency"] == "RWF"

    def test_create_event_with_currency(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "event_type": "wedding",
                "event_date": "2026-12-25",
                "name": "Test Wedding",
                "currency": "USD",
            },
            format="json",
        )

        assert resp.status_code == 201
        assert resp.data["currency"] == "USD"

    def test_update_event_currency(self, api_client, planner, make_event):
        event = make_event(planner, currency="RWF")

        api_client.force_authenticate(user=planner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"currency": "EUR"},
            format="json",
        )

        assert resp.status_code == 200
        assert resp.data["currency"] == "EUR"

    def test_budget_line_inherits_event_currency(
        self, api_client, planner, make_event
    ):
        event = make_event(planner, currency="GBP")

        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-budget-lines", args=[event.id]),
            {
                "category": "venue",
                "description": "Venue rental",
                "estimated_cost": "5000.00",
            },
            format="json",
        )

        assert resp.status_code == 201
        assert resp.data["currency"] == "GBP"


# ---------------------------------------------------------------------------
# Notification Preferences
# ---------------------------------------------------------------------------
class TestNotificationPreference:
    def test_default_preferences(self, vendor_user):
        prefs = NotificationPreference.objects.create(user=vendor_user)
        assert prefs.collaborator_invite is True
        assert prefs.event_status_change is True
        assert prefs.task_assigned is True

    def test_opt_out_collaborator_invite(self, vendor_user):
        prefs = NotificationPreference.objects.create(
            user=vendor_user, collaborator_invite=False
        )
        prefs.refresh_from_db()
        assert prefs.collaborator_invite is False

    def test_one_to_one_constraint(self, vendor_user):
        NotificationPreference.objects.create(user=vendor_user)
        with pytest.raises(IntegrityError):
            NotificationPreference.objects.create(user=vendor_user)
"""Tests for status filter, bulk status transition, vendor portal, and currency."""

import uuid

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from interface.events.models import (
    Event,
    EventCollaborator,
    NotificationPreference,
)
from interface.identity.models import User
from interface.vendors.models import VendorProfile

pytestmark = pytest.mark.django_db


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def planner():
    return User.objects.create_user(
        email="planner@test.com",
        password="testpass123",
        role="planner",
    )


@pytest.fixture
def vendor_user():
    return User.objects.create_user(
        email="vendor@test.com",
        password="testpass123",
        role="vendor",
    )


@pytest.fixture
def vendor_profile(vendor_user):
    return VendorProfile.objects.create(
        user=vendor_user,
        business_name="Test Photography",
        category="photography",
        service_area="Kigali",
        status=VendorProfile.Status.APPROVED,
    )


@pytest.fixture
def make_event():
    """Factory for creating events."""

    def _create(planner, **kwargs):
        defaults = {
            "name": f"Event {uuid.uuid4().hex[:8]}",
            "event_type": "wedding",
            "event_date": "2026-12-25",
            "country": "Rwanda",
            "currency": "RWF",
            "status": "draft",
        }
        defaults.update(kwargs)
        return Event.objects.create(planner=planner, **defaults)

    return _create


# ---------------------------------------------------------------------------
# Event Status Filter
# ---------------------------------------------------------------------------
class TestEventStatusFilter:
    def test_filter_by_single_status(self, api_client, planner, make_event):
        make_event(planner, name="Draft 1", status="draft")
        make_event(planner, name="Active 1", status="active")
        make_event(planner, name="Draft 2", status="draft")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=draft")

        assert resp.status_code == 200
        assert len(resp.data) == 2
        assert all(e["status"] == "draft" for e in resp.data)

    def test_filter_by_multiple_statuses(self, api_client, planner, make_event):
        make_event(planner, name="Draft 1", status="draft")
        make_event(planner, name="Active 1", status="active")
        make_event(planner, name="Completed 1", status="completed")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=draft,active")

        assert resp.status_code == 200
        assert len(resp.data) == 2
        assert {e["status"] for e in resp.data} == {"draft", "active"}

    def test_no_filter_returns_all(self, api_client, planner, make_event):
        make_event(planner, status="draft")
        make_event(planner, status="active")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list"))

        assert resp.status_code == 200
        assert len(resp.data) == 2

    def test_invalid_status_returns_400(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=bogus")

        assert resp.status_code == 400
        assert "Invalid status filter" in resp.data["status"]

    def test_filter_excludes_deleted(self, api_client, planner, make_event):
        make_event(planner, status="draft")
        e = make_event(planner, status="active")
        e.is_deleted = True
        e.save()

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-list") + "?status=active")

        assert resp.status_code == 200
        assert len(resp.data) == 0


# ---------------------------------------------------------------------------
# Bulk Status Transition
# ---------------------------------------------------------------------------
class TestBulkStatusTransition:
    def test_bulk_archive(self, api_client, planner, make_event):
        e1 = make_event(planner, name="E1", status="completed")
        e2 = make_event(planner, name="E2", status="completed")

        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e1.id), str(e2.id)], "status": "archived"},
            format="json",
        )

        assert resp.status_code == 200
        assert len(resp.data["succeeded"]) == 2
        assert len(resp.data["failed"]) == 0
        assert Event.objects.get(id=e1.id).status == "archived"
        assert Event.objects.get(id=e2.id).status == "archived"

    def test_bulk_with_invalid_transition(self, api_client, planner, make_event):
        e1 = make_event(planner, name="E1", status="draft")
        e2 = make_event(planner, name="E2", status="completed")

        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e1.id), str(e2.id)], "status": "archived"},
            format="json",
        )

        assert resp.status_code == 200
        assert str(e2.id) in resp.data["succeeded"]
        failed_ids = [f["id"] for f in resp.data["failed"]]
        assert str(e1.id) in failed_ids

    def test_bulk_not_found_events(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(uuid.uuid4())], "status": "active"},
            format="json",
        )

        assert resp.status_code == 200
        assert len(resp.data["succeeded"]) == 0
        assert len(resp.data["failed"]) == 1
        assert "not found" in resp.data["failed"][0]["error"].lower()

    def test_bulk_missing_fields(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"), {}, format="json"
        )
        assert resp.status_code == 400

    def test_bulk_invalid_status(self, api_client, planner, make_event):
        e = make_event(planner, status="draft")
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-bulk-status-transition"),
            {"event_ids": [str(e.id)], "status": "bogus"},
            format="json",
        )
        assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Vendor Portal
# ---------------------------------------------------------------------------
class TestVendorPortal:
    def test_list_assigned_events(
        self, api_client, planner, vendor_user, vendor_profile, make_event
    ):
        event = make_event(planner, name="Wedding B", status="active")
        EventCollaborator.objects.create(
            event=event,
            user=vendor_user,
            role=EventCollaborator.Role.VENDOR_READ,
            vendor_profile=vendor_profile,
            invited_by=planner,
        )

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(reverse("vendor-portal-events"))

        assert resp.status_code == 200
        assert resp.data["count"] == 1
        assert resp.data["results"][0]["name"] == "Wedding B"

    def test_list_excludes_non_collaboration_events(
        self, api_client, planner, vendor_user, make_event
    ):
        make_event(planner, name="Private", status="active")

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(reverse("vendor-portal-events"))

        assert resp.status_code == 200
        assert resp.data["count"] == 0

    def test_detail_with_access(
        self, api_client, planner, vendor_user, vendor_profile, make_event
    ):
        event = make_event(planner, name="Wedding C", status="active")
        EventCollaborator.objects.create(
            event=event,
            user=vendor_user,
            role=EventCollaborator.Role.VENDOR_READ,
            vendor_profile=vendor_profile,
            invited_by=planner,
        )

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )

        assert resp.status_code == 200
        assert resp.data["name"] == "Wedding C"
        assert "currency" in resp.data

    def test_detail_without_access(
        self, api_client, vendor_user, planner, make_event
    ):
        event = make_event(planner, name="Secret", status="active")

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(
            reverse("vendor-portal-event-detail", args=[event.id])
        )
        assert resp.status_code == 404

    def test_pagination(
        self, api_client, planner, vendor_user, vendor_profile, make_event
    ):
        for i in range(5):
            event = make_event(planner, name=f"Event {i}", status="active")
            EventCollaborator.objects.create(
                event=event,
                user=vendor_user,
                role=EventCollaborator.Role.VENDOR_READ,
                vendor_profile=vendor_profile,
                invited_by=planner,
            )

        api_client.force_authenticate(user=vendor_user)
        resp = api_client.get(
            reverse("vendor-portal-events") + "?page=1&page_size=2"
        )

        assert resp.status_code == 200
        assert resp.data["count"] == 5
        assert resp.data["page"] == 1
        assert resp.data["page_size"] == 2
        assert len(resp.data["results"]) == 2
        assert resp.data["total_pages"] == 3


# ---------------------------------------------------------------------------
# Currency Support
# ---------------------------------------------------------------------------
class TestCurrencySupport:
    def test_event_has_currency(self, api_client, planner, make_event):
        event = make_event(planner, currency="USD")

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-detail", args=[event.id]))

        assert resp.status_code == 200
        assert resp.data["currency"] == "USD"

    def test_event_defaults_to_rwf(self, api_client, planner, make_event):
        event = make_event(planner)

        api_client.force_authenticate(user=planner)
        resp = api_client.get(reverse("event-detail", args=[event.id]))

        assert resp.status_code == 200
        assert resp.data["currency"] == "RWF"

    def test_create_event_with_currency(self, api_client, planner):
        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-list"),
            {
                "event_type": "wedding",
                "event_date": "2026-12-25",
                "name": "Test Wedding",
                "currency": "USD",
            },
            format="json",
        )

        assert resp.status_code == 201
        assert resp.data["currency"] == "USD"

    def test_update_event_currency(self, api_client, planner, make_event):
        event = make_event(planner, currency="RWF")

        api_client.force_authenticate(user=planner)
        resp = api_client.patch(
            reverse("event-detail", args=[event.id]),
            {"currency": "EUR"},
            format="json",
        )

        assert resp.status_code == 200
        assert resp.data["currency"] == "EUR"

    def test_budget_line_inherits_event_currency(
        self, api_client, planner, make_event
    ):
        event = make_event(planner, currency="GBP")

        api_client.force_authenticate(user=planner)
        resp = api_client.post(
            reverse("event-budget-lines", args=[event.id]),
            {
                "category": "venue",
                "description": "Venue rental",
                "estimated_cost": "5000.00",
            },
            format="json",
        )

        assert resp.status_code == 201
        assert resp.data["currency"] == "GBP"


# ---------------------------------------------------------------------------
# Notification Preferences
# ---------------------------------------------------------------------------
class TestNotificationPreference:
    def test_default_preferences(self, vendor_user):
        prefs = NotificationPreference.objects.create(user=vendor_user)
        assert prefs.collaborator_invite is True
        assert prefs.event_status_change is True
        assert prefs.task_assigned is True

    def test_opt_out_collaborator_invite(self, vendor_user):
        prefs = NotificationPreference.objects.create(
            user=vendor_user, collaborator_invite=False
        )
        prefs.refresh_from_db()
        assert prefs.collaborator_invite is False

    def test_one_to_one_constraint(self, vendor_user):
        NotificationPreference.objects.create(user=vendor_user)
        with pytest.raises(Exception):
            NotificationPreference.objects.create(user=vendor_user)
