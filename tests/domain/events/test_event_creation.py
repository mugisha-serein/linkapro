"""Tests for Event construction and the create factory.

Responsibility: Verify that Event can only be created with valid data,
and that the create factory records domain events correctly.
"""

from datetime import UTC, datetime

import pytest

from domain.events.event.entity import Event, EventCreated
from domain.events.event.errors import InvalidEventDetails, InvalidEventType
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money

from .conftest import make_created_event, make_event, uid


class TestEventConstructor:
    """The constructor enforces all invariants at build time."""

    def test_valid_event_constructs_with_defaults(self):
        event = make_event()
        assert event.name == "Test Event"
        assert event.event_type is EventType.WEDDING
        assert event.status is EventStatus.ACTIVE
        assert event.is_deleted is False
        assert event.venue is None
        assert event.expected_guests == 0
        assert event.total_budget == Money(0)

    def test_explicit_id_is_preserved(self):
        event_id = uid()
        event = make_event(id=event_id)
        assert event.id == event_id

    def test_explicit_planner_id_is_preserved(self):
        planner_id = uid()
        event = make_event(planner_id=planner_id)
        assert event.planner_id == planner_id

    def test_planner_id_must_be_uuid(self):
        with pytest.raises(InvalidEventDetails, match="planner_id must be a UUID"):
            make_event(planner_id="not-a-uuid")  # type: ignore[arg-type]

    def test_planner_id_rejects_int(self):
        with pytest.raises(InvalidEventDetails, match="planner_id must be a UUID"):
            make_event(planner_id=12345)  # type: ignore[arg-type]

    def test_event_type_must_be_event_type_enum(self):
        with pytest.raises(InvalidEventType, match="must be a valid EventType"):
            make_event(event_type="wedding")  # type: ignore[arg-type]

    def test_event_type_rejects_string_even_if_valid_value(self):
        with pytest.raises(InvalidEventType):
            make_event(event_type="wedding")  # type: ignore[arg-type]

    def test_event_date_must_be_date(self):
        with pytest.raises(InvalidEventDetails, match="event_date must be a date"):
            make_event(event_date="2025-01-01")  # type: ignore[arg-type]

    def test_event_date_rejects_datetime(self):
        with pytest.raises(InvalidEventDetails, match="event_date must be a date"):
            make_event(event_date=datetime(2025, 1, 1, tzinfo=UTC))  # type: ignore[arg-type]

    def test_created_at_must_be_timezone_aware(self):
        with pytest.raises(InvalidEventDetails, match="created_at must be a timezone"):
            make_event(created_at=datetime(2025, 1, 1))  # type: ignore[arg-type]  # noqa: DTZ001 - intentional naive datetime for validation test

    def test_updated_at_must_be_timezone_aware(self):
        with pytest.raises(InvalidEventDetails, match="updated_at must be a timezone"):
            make_event(updated_at=datetime(2025, 1, 1))  # type: ignore[arg-type]  # noqa: DTZ001 - intentional naive datetime for validation test


class TestEventCreateFactory:
    """The create factory is the sanctioned creation path."""

    def test_create_returns_event_instance(self):
        event = make_created_event()
        assert isinstance(event, Event)

    def test_create_records_event_created_domain_event(self):
        event = make_created_event()
        events = event.pull_events()
        assert len(events) == 1
        assert isinstance(events[0], EventCreated)

    def test_create_domain_event_contains_correct_ids(self):
        event_id = uid()
        planner_id = uid()
        event = make_created_event(id=event_id, planner_id=planner_id)
        domain_event = event.pull_events()[0]
        assert domain_event.event_id == event_id
        assert domain_event.planner_id == planner_id

    def test_create_domain_event_has_aware_timestamp(self):
        event = make_created_event()
        ts = event.pull_events()[0].occurred_at
        assert isinstance(ts, datetime)
        assert ts.tzinfo is not None

    def test_create_records_only_one_event(self):
        event = make_created_event()
        assert len(event.pull_events()) == 1

    def test_create_event_starts_in_active_status(self):
        event = make_created_event()
        assert event.status is EventStatus.ACTIVE

    def test_create_event_is_not_deleted(self):
        event = make_created_event()
        assert event.is_deleted is False

    def test_create_with_all_parameters(self):
        event = make_created_event(
            venue="Kigali Arena",
            expected_guests=500,
            total_budget=100000,
        )
        assert event.venue == "Kigali Arena"
        assert event.expected_guests == 500
        assert event.total_budget == Money(100000)

    def test_create_event_type_validated_at_construction(self):
        with pytest.raises(InvalidEventType):
            make_created_event(event_type="wedding")  # type: ignore[arg-type]
