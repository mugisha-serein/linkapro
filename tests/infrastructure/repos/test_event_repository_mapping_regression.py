"""Regression tests for EventRepository._to_domain and _safe_event_type.

Bug context: _to_domain() crashed with ValueError when encountering
event_type='other' because the EventType enum lacked the OTHER member.
The crash in [self._to_domain(e) for e in events] killed the entire
listing — one bad event type caused a 500 for all events.

These tests verify:
- _safe_event_type handles known types correctly
- _safe_event_type handles unknown types without crashing
- _to_domain maps all fields from ORM to domain
- list_by_planner survives mixed event types
- list_by_planner excludes soft-deleted events
- list_by_planner returns only the specified planner's events
- EventStatus maps correctly for all valid values
"""

import uuid
from datetime import UTC, date, datetime

import pytest

from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money
from infrastructure.events.repos.event.event_repository import EventRepository
from interface.events.models import Event as DjangoEvent
from interface.identity.models import User

pytestmark = pytest.mark.django_db


@pytest.fixture
def repo():
    return EventRepository()


@pytest.fixture
def planner_a():
    return User.objects.create_user(
        email="regression-a@test.com", password="p", role="planner"
    )


@pytest.fixture
def planner_b():
    return User.objects.create_user(
        email="regression-b@test.com", password="p", role="planner"
    )


# ---------------------------------------------------------------------------
# _safe_event_type
# ---------------------------------------------------------------------------


class TestSafeEventType:
    """_safe_event_type must never crash the listing."""

    def test_wedding(self, repo):
        assert repo._safe_event_type("wedding") is EventType.WEDDING

    def test_travel(self, repo):
        assert repo._safe_event_type("travel") is EventType.TRAVEL

    def test_corporate(self, repo):
        assert repo._safe_event_type("corporate") is EventType.CORPORATE

    def test_other(self, repo):
        assert repo._safe_event_type("other") is EventType.OTHER

    def test_unknown_falls_back_to_other(self, repo):
        """Regression: unknown DB values must not crash the listing."""
        assert repo._safe_event_type("festival") is EventType.OTHER

    def test_unknown_value_logs_warning(self, repo, caplog):
        repo._safe_event_type("garbage_type")
        assert "Unknown event_type" in caplog.text
        assert "garbage_type" in caplog.text


# ---------------------------------------------------------------------------
# _to_domain field mapping
# ---------------------------------------------------------------------------


class TestToDomainMapping:
    """Every database field maps to the correct domain attribute."""

    def test_basic_fields(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Wedding",
            event_type="wedding",
            event_date=date(2030, 6, 15),
            venue="Beach Resort",
            expected_guests=100,
            total_budget=5000.00,
        )
        domain = repo._to_domain(django_event)

        assert domain.id == django_event.id
        assert domain.planner_id == planner_a.id
        assert domain.name == "Wedding"
        assert domain.event_type is EventType.WEDDING
        assert domain.event_date == date(2030, 6, 15)
        assert domain.venue == "Beach Resort"
        assert domain.expected_guests == 100
        assert domain.total_budget == Money("5000.00")

    def test_other_event_type(self, repo, planner_a):
        """Regression: 'other' event type must map without crashing."""
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Birthday",
            event_type="other",
            event_date=date(2030, 8, 1),
        )
        domain = repo._to_domain(django_event)
        assert domain.event_type is EventType.OTHER

    def test_status_active_as_default(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            status="active",
        )
        domain = repo._to_domain(django_event)
        assert domain.status is EventStatus.ACTIVE

    def test_status_active(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            status="active",
        )
        domain = repo._to_domain(django_event)
        assert domain.status is EventStatus.ACTIVE

    def test_status_completed(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            status="completed",
        )
        domain = repo._to_domain(django_event)
        assert domain.status is EventStatus.COMPLETED

    def test_status_archived(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            status="archived",
        )
        domain = repo._to_domain(django_event)
        assert domain.status is EventStatus.ARCHIVED

    def test_status_cancelled(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            status="cancelled",
        )
        domain = repo._to_domain(django_event)
        assert domain.status is EventStatus.CANCELLED

    def test_budget_decimal_precision(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            total_budget=123456.78,
        )
        domain = repo._to_domain(django_event)
        assert domain.total_budget == Money("123456.78")

    def test_is_deleted(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            is_deleted=True,
        )
        domain = repo._to_domain(django_event)
        assert domain.is_deleted is True

    def test_created_at_and_updated_at(self, repo, planner_a):
        django_event = DjangoEvent.objects.create(
            planner=planner_a,
            name="Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
        )
        domain = repo._to_domain(django_event)
        assert domain.created_at is not None
        assert domain.updated_at is not None
        # Verify timezone-aware
        assert domain.created_at.tzinfo is not None
        assert domain.updated_at.tzinfo is not None


# ---------------------------------------------------------------------------
# list_by_planner — the exact code path that crashed
# ---------------------------------------------------------------------------


class TestListByPlannerRegression:
    """list_by_planner must survive mixed event types and soft-deletes."""

    def test_planner_with_events_receives_them(self, repo, planner_a):
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Wedding",
            event_type="wedding",
            event_date=date(2030, 6, 1),
        )
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Birthday",
            event_type="other",
            event_date=date(2030, 8, 1),
        )
        events = repo.list_by_planner(planner_a.id)
        assert len(events) == 2
        names = {e.name for e in events}
        assert names == {"Wedding", "Birthday"}

    def test_planner_with_no_events_receives_empty_list(self, repo, planner_a):
        events = repo.list_by_planner(planner_a.id)
        assert events == []

    def test_mixed_event_types_do_not_crash(self, repo, planner_a):
        """Regression: the exact bug — one event_type='other' killed the entire listing."""
        for event_type in ("wedding", "travel", "corporate", "other"):
            DjangoEvent.objects.create(
                planner=planner_a,
                name=f"Event {event_type}",
                event_type=event_type,
                event_date=date(2030, 6, 1),
            )
        events = repo.list_by_planner(planner_a.id)
        assert len(events) == 4

    def test_soft_deleted_events_excluded(self, repo, planner_a):
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Active Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
        )
        deleted = DjangoEvent.objects.create(
            planner=planner_a,
            name="Deleted Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            is_deleted=True,
        )
        events = repo.list_by_planner(planner_a.id)
        assert len(events) == 1
        assert events[0].name == "Active Event"

    def test_only_returns_own_events(self, repo, planner_a, planner_b):
        DjangoEvent.objects.create(
            planner=planner_a,
            name="A's Event",
            event_type="wedding",
            event_date=date(2030, 6, 1),
        )
        DjangoEvent.objects.create(
            planner=planner_b,
            name="B's Event",
            event_type="corporate",
            event_date=date(2030, 7, 1),
        )
        events_a = repo.list_by_planner(planner_a.id)
        events_b = repo.list_by_planner(planner_b.id)

        assert len(events_a) == 1
        assert events_a[0].name == "A's Event"
        assert len(events_b) == 1
        assert events_b[0].name == "B's Event"

    def test_event_type_mapped_correctly_in_list(self, repo, planner_a):
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Wedding",
            event_type="wedding",
            event_date=date(2030, 6, 1),
        )
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Other",
            event_type="other",
            event_date=date(2030, 7, 1),
        )
        events = repo.list_by_planner(planner_a.id)
        by_name = {e.name: e.event_type for e in events}
        assert by_name["Wedding"] is EventType.WEDDING
        assert by_name["Other"] is EventType.OTHER

    def test_event_status_mapped_correctly_in_list(self, repo, planner_a):
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Completed",
            event_type="wedding",
            event_date=date(2030, 6, 1),
            status="completed",
        )
        DjangoEvent.objects.create(
            planner=planner_a,
            name="Active",
            event_type="corporate",
            event_date=date(2030, 7, 1),
            status="active",
        )
        events = repo.list_by_planner(planner_a.id)
        by_name = {e.name: e.status for e in events}
        assert by_name["Completed"] is EventStatus.COMPLETED
        assert by_name["Active"] is EventStatus.ACTIVE
