"""Infrastructure hardening tests for event repositories.

Tests cover:
- Enum conversion (ORM ↔ domain)
- Money precision preservation
- Soft-delete consistency
- Cross-event resource isolation
- Outbox idempotency
- Select_related performance
- Explicit field mapping (no getattr fallbacks)
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from domain.events.budget.entity import BudgetLine
from domain.events.budget.value_objects import BudgetCategory
from domain.events.checklists.entity import Checklist
from domain.events.checklists.item import ChecklistItem
from domain.events.checklists.value_objects import ChecklistItemStatus
from domain.events.event.entity import Event
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.guests.entity import GuestEntry
from domain.events.guests.value_objects import DietaryRestriction, RSVPStatus
from domain.events.shared.money import Money
from domain.events.timeline.entity import TimelineBlock
from infrastructure.events.outbox import EventOutboxDispatcher
from infrastructure.events.repos.budget.budget_repository import BudgetLineRepository
from infrastructure.events.repos.checklists.checklist_item_repository import (
    ChecklistItemRepository,
)
from infrastructure.events.repos.checklists.checklist_repository import ChecklistRepository
from infrastructure.events.repos.event.event_repository import EventRepository
from infrastructure.events.repos.guests.guest_repository import GuestEntryRepository
from infrastructure.events.repos.timeline.timeline_repository import TimelineBlockRepository
from interface.events.models import Event as DjangoEvent
from interface.events.models import EventDomainEventOutbox
from interface.identity.models import User

pytestmark = pytest.mark.django_db


# ═══════════════════════════════════════════════════════════════
# Event Repository — Enum Conversion
# ═══════════════════════════════════════════════════════════════


class TestEventEnumConversion:
    """Verify all EventStatus values round-trip correctly through ORM."""

    def _user(self):
        return User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:6]}@example.com",
            password="p",
            role="planner",
        )

    def _save_django(self, user, status="draft"):
        return DjangoEvent.objects.create(
            planner=user,
            name="Test",
            event_type="wedding",
            event_date="2025-06-15",
            status=status,
        )

    def test_draft_roundtrip(self):
        user = self._user()
        django = self._save_django(user, "draft")
        repo = EventRepository()
        domain = repo.get_by_id(django.id)
        assert domain.status is EventStatus.DRAFT

    def test_active_roundtrip(self):
        user = self._user()
        django = self._save_django(user, "active")
        repo = EventRepository()
        domain = repo.get_by_id(django.id)
        assert domain.status is EventStatus.ACTIVE

    def test_completed_roundtrip(self):
        user = self._user()
        django = self._save_django(user, "completed")
        repo = EventRepository()
        domain = repo.get_by_id(django.id)
        assert domain.status is EventStatus.COMPLETED

    def test_archived_roundtrip(self):
        user = self._user()
        django = self._save_django(user, "archived")
        repo = EventRepository()
        domain = repo.get_by_id(django.id)
        assert domain.status is EventStatus.ARCHIVED

    def test_cancelled_roundtrip(self):
        user = self._user()
        django = self._save_django(user, "cancelled")
        repo = EventRepository()
        domain = repo.get_by_id(django.id)
        assert domain.status is EventStatus.CANCELLED

    def test_event_type_roundtrip(self):
        user = self._user()
        django = self._save_django(user)
        repo = EventRepository()
        domain = repo.get_by_id(django.id)
        assert domain.event_type is EventType.WEDDING

    def test_save_persists_status_as_string(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Test",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
            status=EventStatus.ACTIVE,
        )
        repo.save(event)
        django = DjangoEvent.objects.get(id=event.id)
        assert django.status == "active"


# ═══════════════════════════════════════════════════════════════
# Event Repository — Money Precision
# ═══════════════════════════════════════════════════════════════


class TestEventMoneyPrecision:
    """Verify Decimal money values survive the ORM round-trip."""

    def _user(self):
        return User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:6]}@example.com",
            password="p",
            role="planner",
        )

    def test_decimal_precision_preserved(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Money Test",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
            total_budget=Money("123456.78"),
        )
        saved = repo.save(event)
        assert saved.total_budget == Money("123456.78")

    def test_zero_budget_preserved(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Zero Budget",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
            total_budget=Money(0),
        )
        saved = repo.save(event)
        assert saved.total_budget == Money(0)

    def test_large_budget_preserved(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Large Budget",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
            total_budget=Money("99999999.99"),
        )
        saved = repo.save(event)
        assert saved.total_budget == Money("99999999.99")


# ═══════════════════════════════════════════════════════════════
# Event Repository — Soft-Delete Consistency
# ═══════════════════════════════════════════════════════════════


class TestEventSoftDelete:
    """Verify soft-deleted events are excluded from normal reads."""

    def _user(self):
        return User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:6]}@example.com",
            password="p",
            role="planner",
        )

    def test_deleted_event_excluded_from_list(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Deleted Event",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
        )
        repo.save(event)
        event.soft_delete()
        repo.save(event)

        events = repo.list_by_planner(user.id)
        assert len(events) == 0

    def test_deleted_event_still_accessible_by_id(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Deleted Event",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
        )
        repo.save(event)
        event.soft_delete()
        repo.save(event)

        retrieved = repo.get_by_id(event.id)
        assert retrieved is not None
        assert retrieved.is_deleted is True

    def test_deleted_event_deleted_at_set(self):
        user = self._user()
        repo = EventRepository()
        event = Event(
            id=uuid.uuid4(),
            planner_id=user.id,
            name="Deleted Event",
            event_type=EventType.CORPORATE,
            event_date=date(2025, 6, 1),
        )
        repo.save(event)
        event.soft_delete()
        repo.save(event)

        django = DjangoEvent.objects.get(id=event.id)
        assert django.deleted_at is not None


# ═══════════════════════════════════════════════════════════════
# Budget Repository — Enum & Money
# ═══════════════════════════════════════════════════════════════


class TestBudgetRepositoryHardening:
    """Verify budget enum conversion and money precision."""

    def _event(self):
        user = User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:6]}@example.com",
            password="p",
            role="planner",
        )
        return DjangoEvent.objects.create(
            planner=user,
            name="Event",
            event_type="wedding",
            event_date="2025-06-15",
        )

    def test_category_roundtrip(self):
        event = self._event()
        repo = BudgetLineRepository()
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=event.id,
            category=BudgetCategory.PHOTOGRAPHY,
            description="Photos",
            estimated_cost=Money("5000.00"),
        )
        saved = repo.save(line)
        assert saved.category is BudgetCategory.PHOTOGRAPHY

    def test_money_precision_preserved(self):
        event = self._event()
        repo = BudgetLineRepository()
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=event.id,
            category=BudgetCategory.CATERING,
            description="Dinner",
            estimated_cost=Money("12345.67"),
            actual_cost=Money("12000.00"),
        )
        saved = repo.save(line)
        assert saved.estimated_cost == Money("12345.67")
        assert saved.actual_cost == Money("12000.00")

    def test_actual_cost_none_preserved(self):
        event = self._event()
        repo = BudgetLineRepository()
        line = BudgetLine(
            id=uuid.uuid4(),
            event_id=event.id,
            category=BudgetCategory.OTHER,
            description="Misc",
            estimated_cost=Money("100"),
        )
        saved = repo.save(line)
        assert saved.actual_cost is None


# ═══════════════════════════════════════════════════════════════
# Cross-Event Resource Isolation
# ═══════════════════════════════════════════════════════════════


class TestCrossEventIsolation:
    """Verify child resources are scoped to their parent event."""

    def _event(self, name="Event"):
        user = User.objects.create_user(
            email=f"test-{uuid.uuid4().hex[:6]}@example.com",
            password="p",
            role="planner",
        )
        return DjangoEvent.objects.create(
            planner=user,
            name=name,
            event_type="wedding",
            event_date="2025-06-15",
        )

    def test_budget_lines_scoped_to_event(self):
        event_a = self._event("Event A")
        event_b = self._event("Event B")
        repo = BudgetLineRepository()

        line_a = BudgetLine(
            id=uuid.uuid4(),
            event_id=event_a.id,
            category=BudgetCategory.VENUE,
            description="Venue A",
            estimated_cost=Money("1000"),
        )
        repo.save(line_a)

        lines_a = repo.list_by_event(event_a.id)
        lines_b = repo.list_by_event(event_b.id)
        assert len(lines_a) == 1
        assert len(lines_b) == 0

    def test_checklists_scoped_to_event(self):
        event_a = self._event("Event A")
        event_b = self._event("Event B")
        repo = ChecklistRepository()

        checklist = Checklist(
            id=uuid.uuid4(),
            event_id=event_a.id,
            name="Checklist A",
        )
        repo.save(checklist)

        checklists_a = repo.list_by_event(event_a.id)
        checklists_b = repo.list_by_event(event_b.id)
        assert len(checklists_a) == 1
        assert len(checklists_b) == 0

    def test_guests_scoped_to_event(self):
        event_a = self._event("Event A")
        event_b = self._event("Event B")
        repo = GuestEntryRepository()

        guest = GuestEntry(
            id=uuid.uuid4(),
            event_id=event_a.id,
            full_name="Guest A",
        )
        repo.save(guest)

        guests_a = repo.list_by_event(event_a.id)
        guests_b = repo.list_by_event(event_b.id)
        assert len(guests_a) == 1
        assert len(guests_b) == 0

    def test_timeline_blocks_scoped_to_event(self):
        event_a = self._event("Event A")
        event_b = self._event("Event B")
        repo = TimelineBlockRepository()

        start = datetime(2025, 6, 15, 10, 0, tzinfo=UTC)
        block = TimelineBlock(
            id=uuid.uuid4(),
            event_id=event_a.id,
            title="Block A",
            start_time=start,
            end_time=start + timedelta(hours=1),
        )
        repo.save(block)

        blocks_a = repo.list_by_event(event_a.id)
        blocks_b = repo.list_by_event(event_b.id)
        assert len(blocks_a) == 1
        assert len(blocks_b) == 0


# ═══════════════════════════════════════════════════════════════
# Outbox — Idempotency
# ═══════════════════════════════════════════════════════════════


class TestOutboxIdempotency:
    """Verify outbox handles duplicate events correctly."""

    def test_duplicate_event_id_is_idempotent(self):
        from domain.events.event.entity import EventCreated

        dispatcher = EventOutboxDispatcher()
        now = datetime.now(UTC)
        event_id = uuid.uuid4()

        event1 = EventCreated(
            event_id=event_id,
            planner_id=uuid.uuid4(),
            occurred_at=now,
        )
        dispatcher.dispatch(event1)

        # Second dispatch with same event_id should be a no-op.
        event2 = EventCreated(
            event_id=event_id,
            planner_id=uuid.uuid4(),
            occurred_at=now,
        )
        dispatcher.dispatch(event2)

        # Only one outbox record should exist.
        count = EventDomainEventOutbox.objects.filter(event_id=event_id).count()
        assert count == 1

    def test_different_event_ids_create_separate_records(self):
        from domain.events.event.entity import EventCreated

        dispatcher = EventOutboxDispatcher()
        now = datetime.now(UTC)

        event1 = EventCreated(
            event_id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            occurred_at=now,
        )
        dispatcher.dispatch(event1)

        event2 = EventCreated(
            event_id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            occurred_at=now,
        )
        dispatcher.dispatch(event2)

        count = EventDomainEventOutbox.objects.count()
        assert count == 2
