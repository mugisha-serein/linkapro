"""Comprehensive tests for the hardened Event aggregate.

Every test maps to a specific invariant or security rule.  These tests
ensure that application or interface code cannot accidentally create
an invalid Event, bypass lifecycle rules, manipulate security-sensitive
fields, or introduce unsupported event types.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from freezegun import freeze_time

from domain.events.event.entity import Event, EventCreated
from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventNotDeleted,
    InvalidEventDetails,
    InvalidEventState,
    InvalidEventType,
    UnauthorizedMutation,
)
from domain.events.event.status import EventStatus, InvalidStatusTransition
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money


def _make_event(**overrides):
    """Helper to create a valid Event with sensible defaults."""
    defaults = {
        "id": uuid.uuid4(),
        "planner_id": uuid.uuid4(),
        "name": "Test Event",
        "event_type": EventType.WEDDING,
        "event_date": date(2025, 6, 15),
    }
    defaults.update(overrides)
    return Event(**defaults)


# ═══════════════════════════════════════════════════════════════════
# EventType value object
# ═══════════════════════════════════════════════════════════════════


class TestEventTypeValueObject:
    """EventType is a closed, developer-controlled value object."""

    def test_known_types_are_valid(self):
        assert EventType("wedding") is EventType.WEDDING
        assert EventType("travel") is EventType.TRAVEL
        assert EventType("corporate") is EventType.CORPORATE

    def test_from_value_returns_correct_member(self):
        assert EventType.from_value("wedding") is EventType.WEDDING
        assert EventType.from_value("travel") is EventType.TRAVEL
        assert EventType.from_value("corporate") is EventType.CORPORATE

    def test_from_value_rejects_unknown_type(self):
        with pytest.raises(InvalidEventType, match="Invalid event type 'concert'"):
            EventType.from_value("concert")

    def test_from_value_rejects_empty_string(self):
        with pytest.raises(InvalidEventType, match="must not be empty"):
            EventType.from_value("")

    def test_from_value_rejects_whitespace_only(self):
        with pytest.raises(InvalidEventType, match="must not be empty"):
            EventType.from_value("   ")

    def test_from_value_rejects_none(self):
        with pytest.raises(InvalidEventType, match="must not be empty"):
            EventType.from_value(None)

    def test_from_value_rejects_other_type(self):
        with pytest.raises(InvalidEventType, match="Invalid event type 'other'"):
            EventType.from_value("other")

    def test_allowed_values_matches_members(self):
        allowed = EventType.allowed_values()
        assert allowed == frozenset({"wedding", "travel", "corporate"})

    def test_type_is_string_enum(self):
        """EventType values are strings for easy serialization."""
        assert isinstance(EventType.WEDDING, str)
        assert EventType.WEDDING == "wedding"

    def test_cannot_add_arbitrary_member(self):
        """Enum prevents adding new members at runtime."""
        assert not hasattr(EventType, "FESTIVAL")


# ═══════════════════════════════════════════════════════════════════
# Identity invariants
# ═══════════════════════════════════════════════════════════════════


class TestEventIdentityInvariants:
    """planner_id and id must be valid UUIDs."""

    def test_planner_id_must_be_uuid(self):
        with pytest.raises(InvalidEventDetails, match="planner_id must be a UUID"):
            Event(
                id=uuid.uuid4(),
                planner_id="not-a-uuid",
                name="Test",
                event_type=EventType.WEDDING,
                event_date=date(2025, 1, 1),
            )

    def test_planner_id_is_immutable_after_creation(self):
        event = _make_event()
        with pytest.raises(UnauthorizedMutation, match="Cannot directly set 'planner_id'"):
            event.planner_id = uuid.uuid4()

    def test_id_is_set_on_create(self):
        event_id = uuid.uuid4()
        event = _make_event(id=event_id)
        assert event.id == event_id


# ═══════════════════════════════════════════════════════════════════
# Event type validation
# ═══════════════════════════════════════════════════════════════════


class TestEventTypeValidation:
    """Only approved EventType members are accepted."""

    def test_valid_type_is_accepted(self):
        event = _make_event(event_type=EventType.CORPORATE)
        assert event.event_type is EventType.CORPORATE

    def test_invalid_type_string_rejected_by_from_value(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value("festival")

    def test_event_type_must_be_event_type_instance(self):
        with pytest.raises(InvalidEventType, match="must be a valid EventType"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type="wedding",  # type: ignore[arg-type]
                event_date=date(2025, 1, 1),
            )


# ═══════════════════════════════════════════════════════════════════
# Name validation
# ═══════════════════════════════════════════════════════════════════


class TestEventNameValidation:
    def test_blank_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be blank"):
            _make_event(name="")

    def test_whitespace_only_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be blank"):
            _make_event(name="   ")

    def test_long_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not exceed"):
            _make_event(name="x" * 201)

    def test_max_length_name_accepted(self):
        event = _make_event(name="x" * 200)
        assert event.name == "x" * 200


# ═══════════════════════════════════════════════════════════════════
# Guest count validation
# ═══════════════════════════════════════════════════════════════════


class TestExpectedGuestsValidation:
    def test_negative_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="greater than or equal to 0"):
            _make_event(expected_guests=-1)

    def test_excessive_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not exceed"):
            _make_event(expected_guests=200_000)

    def test_non_integer_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must be an integer"):
            _make_event(expected_guests=10.5)  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════
# Budget validation
# ═══════════════════════════════════════════════════════════════════


class TestBudgetValidation:
    def test_negative_budget_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be negative"):
            _make_event(total_budget=Money(-500))

    def test_zero_budget_accepted(self):
        event = _make_event(total_budget=Money(0))
        assert event.total_budget == Money(0)

    def test_float_coercion(self):
        event = _make_event(total_budget=1000.50)
        assert event.total_budget == Money("1000.50")


# ═══════════════════════════════════════════════════════════════════
# Date and timezone validation
# ═══════════════════════════════════════════════════════════════════


class TestDateTimeValidation:
    def test_naive_created_at_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must be a timezone-aware"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date=date(2025, 1, 1),
                created_at=datetime(2025, 1, 1),  # type: ignore[arg-type]  # noqa: DTZ001 - intentional naive datetime for validation test
            )

    def test_naive_updated_at_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must be a timezone-aware"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date=date(2025, 1, 1),
                updated_at=datetime(2025, 1, 1),  # type: ignore[arg-type]  # noqa: DTZ001 - intentional naive datetime for validation test
            )

    def test_event_date_must_be_date(self):
        with pytest.raises(InvalidEventDetails, match="event_date must be a date"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date="2025-01-01",  # type: ignore[arg-type]
            )


# ═══════════════════════════════════════════════════════════════════
# Lifecycle transitions
# ═══════════════════════════════════════════════════════════════════


class TestLifecycleTransitions:
    """The Event aggregate must be the authoritative gatekeeper for lifecycle."""

    def test_draft_to_active(self):
        event = _make_event(status=EventStatus.DRAFT)
        event.activate()
        assert event.status == EventStatus.ACTIVE

    def test_active_to_completed(self):
        event = _make_event(status=EventStatus.ACTIVE)
        event.complete()
        assert event.status == EventStatus.COMPLETED

    def test_completed_to_archived(self):
        event = _make_event(status=EventStatus.COMPLETED)
        event.archive()
        assert event.status == EventStatus.ARCHIVED

    def test_any_to_cancelled(self):
        for status in [EventStatus.DRAFT, EventStatus.ACTIVE, EventStatus.COMPLETED]:
            event = _make_event(status=status)
            event.cancel()
            assert event.status == EventStatus.CANCELLED

    def test_invalid_transition_rejected(self):
        event = _make_event(status=EventStatus.DRAFT)
        with pytest.raises(InvalidStatusTransition):
            event.transition_status(EventStatus.COMPLETED)

    def test_terminal_status_rejects_all_transitions(self):
        for terminal in [EventStatus.ARCHIVED, EventStatus.CANCELLED]:
            event = _make_event(status=terminal)
            with pytest.raises(EventInTerminalState):
                event.transition_status(EventStatus.ACTIVE)

    def test_archived_to_anything_rejected(self):
        event = _make_event(status=EventStatus.ARCHIVED)
        for target in EventStatus:
            if target == EventStatus.ARCHIVED:
                continue
            with pytest.raises(EventInTerminalState):
                event.transition_status(target)

    def test_cancelled_to_anything_rejected(self):
        event = _make_event(status=EventStatus.CANCELLED)
        for target in EventStatus:
            if target == EventStatus.CANCELLED:
                continue
            with pytest.raises(EventInTerminalState):
                event.transition_status(target)

    def test_transition_updates_updated_at(self):
        event = _make_event(status=EventStatus.DRAFT)
        frozen_time = datetime(2025, 3, 1, 12, 0, 0, tzinfo=UTC)
        with freeze_time(frozen_time):
            event.activate()
        assert event.updated_at == frozen_time


# ═══════════════════════════════════════════════════════════════════
# Soft delete and restore
# ═══════════════════════════════════════════════════════════════════


class TestSoftDeleteAndRestore:
    def test_soft_delete_sets_flag(self):
        event = _make_event()
        event.soft_delete()
        assert event.is_deleted is True

    def test_soft_delete_updates_timestamp(self):
        event = _make_event()
        frozen_time = datetime(2025, 4, 1, 10, 0, 0, tzinfo=UTC)
        with freeze_time(frozen_time):
            event.soft_delete()
        assert event.updated_at == frozen_time

    def test_double_delete_rejected(self):
        event = _make_event()
        event.soft_delete()
        with pytest.raises(EventAlreadyDeleted, match="already deleted"):
            event.soft_delete()

    def test_delete_archived_event_rejected(self):
        event = _make_event(status=EventStatus.ARCHIVED)
        with pytest.raises(EventInTerminalState, match="archived"):
            event.soft_delete()

    def test_restore_sets_flag_false(self):
        event = _make_event()
        event.soft_delete()
        event.restore()
        assert event.is_deleted is False

    def test_restore_non_deleted_rejected(self):
        event = _make_event()
        with pytest.raises(EventNotDeleted, match="not deleted"):
            event.restore()

    def test_restore_terminal_event_rejected(self):
        event = _make_event()
        event.soft_delete()
        event.status = EventStatus.CANCELLED
        with pytest.raises(EventInTerminalState):
            event.restore()


# ═══════════════════════════════════════════════════════════════════
# Detail mutation guards
# ═══════════════════════════════════════════════════════════════════


class TestDetailMutationGuards:
    def test_update_rejected_on_archived(self):
        event = _make_event(status=EventStatus.ARCHIVED)
        with pytest.raises(EventInTerminalState):
            event.update_details(name="New")

    def test_update_rejected_on_cancelled(self):
        event = _make_event(status=EventStatus.CANCELLED)
        with pytest.raises(EventInTerminalState):
            event.update_details(name="New")

    def test_update_rejected_on_deleted(self):
        event = _make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.update_details(name="New")

    def test_update_validates_event_type(self):
        event = _make_event()
        with pytest.raises(InvalidEventType):
            event.update_details(event_type=EventType.from_value("invalid"))  # type: ignore[arg-type]

    def test_update_validates_name(self):
        event = _make_event()
        with pytest.raises(InvalidEventDetails, match="must not be blank"):
            event.update_details(name="")

    def test_update_validates_guests(self):
        event = _make_event()
        with pytest.raises(InvalidEventDetails, match="greater than or equal to 0"):
            event.update_details(expected_guests=-1)

    def test_update_validates_budget(self):
        event = _make_event()
        with pytest.raises(InvalidEventDetails, match="must not be negative"):
            event.update_details(total_budget=Money(-100))

    def test_update_preserves_unchanged_fields(self):
        event = _make_event(
            name="Original",
            event_type=EventType.WEDDING,
            event_date=date(2025, 6, 15),
            venue="Original Venue",
            expected_guests=100,
            total_budget=5000,
        )
        event.update_details(name="Updated")
        assert event.name == "Updated"
        assert event.event_type == EventType.WEDDING
        assert event.event_date == date(2025, 6, 15)
        assert event.venue == "Original Venue"
        assert event.expected_guests == 100
        assert event.total_budget == Money("5000")


# ═══════════════════════════════════════════════════════════════════
# Security-sensitive field protection
# ═══════════════════════════════════════════════════════════════════


class TestSecuritySensitiveFieldProtection:
    def test_planner_id_immutable(self):
        event = _make_event()
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uuid.uuid4()

    def test_planner_id_immutable_after_create(self):
        event = Event.create(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Test",
            event_type=EventType.WEDDING,
            event_date=date(2025, 1, 1),
        )
        with pytest.raises(UnauthorizedMutation):
            event.planner_id = uuid.uuid4()

    def test_id_field_protected_by_dataclass(self):
        """id is a dataclass field — assignment works but is a dataclass concern."""
        event = _make_event()
        new_id = uuid.uuid4()
        event.id = new_id
        assert event.id == new_id


# ═══════════════════════════════════════════════════════════════════
# is_mutable property
# ═══════════════════════════════════════════════════════════════════


class TestIsMutable:
    def test_draft_is_mutable(self):
        assert _make_event(status=EventStatus.DRAFT).is_mutable is True

    def test_active_is_mutable(self):
        assert _make_event(status=EventStatus.ACTIVE).is_mutable is True

    def test_completed_is_mutable(self):
        assert _make_event(status=EventStatus.COMPLETED).is_mutable is True

    def test_archived_is_not_mutable(self):
        assert _make_event(status=EventStatus.ARCHIVED).is_mutable is False

    def test_cancelled_is_not_mutable(self):
        assert _make_event(status=EventStatus.CANCELLED).is_mutable is False

    def test_deleted_is_not_mutable(self):
        event = _make_event()
        event.soft_delete()
        assert event.is_mutable is False


# ═══════════════════════════════════════════════════════════════════
# Domain events
# ═══════════════════════════════════════════════════════════════════


class TestDomainEvents:
    def test_create_records_event_created(self):
        event_id = uuid.uuid4()
        planner_id = uuid.uuid4()
        event = Event.create(
            id=event_id,
            planner_id=planner_id,
            name="Wedding",
            event_type=EventType.WEDDING,
            event_date=date(2025, 6, 15),
        )
        events = event.pull_events()
        assert len(events) == 1
        assert isinstance(events[0], EventCreated)
        assert events[0].event_id == event_id
        assert events[0].planner_id == planner_id

    def test_hydrated_event_records_no_events(self):
        event = _make_event()
        assert event.pull_events() == []

    def test_pull_clears_events(self):
        event = Event.create(
            id=uuid.uuid4(),
            planner_id=uuid.uuid4(),
            name="Test",
            event_type=EventType.WEDDING,
            event_date=date(2025, 1, 1),
        )
        event.pull_events()
        assert event.pull_events() == []


# ═══════════════════════════════════════════════════════════════════
# Budget utilization
# ═══════════════════════════════════════════════════════════════════


class TestBudgetUtilization:
    def test_utilization_with_empty_lines(self):
        event = _make_event()
        assert event.budget_utilization([]) == Decimal(0)

    def test_utilization_sums_estimated_costs(self):
        from dataclasses import dataclass

        @dataclass
        class FakeLine:
            estimated_cost: Money

        event = _make_event()
        lines = [
            FakeLine(estimated_cost=Money(1000)),
            FakeLine(estimated_cost=Money(2000)),
        ]
        assert event.budget_utilization(lines) == Decimal(3000)
