"""Tests for Event update_details operations.

Responsibility: update_details must validate then apply atomically.
If any validation fails, no field is mutated.
"""

from datetime import UTC, date, datetime

import pytest
from freezegun import freeze_time

from domain.events.event.entity import MAX_VENUE_LENGTH
from domain.events.event.errors import (
    EventInTerminalState,
    InvalidEventDetails,
    InvalidEventState,
    InvalidEventType,
)
from domain.events.event.status import EventStatus
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money

from .conftest import make_event


class TestUpdateDetailsValidOperations:
    """update_details applies valid changes correctly."""

    def test_update_name(self):
        event = make_event()
        event.update_details(name="New Name")
        assert event.name == "New Name"

    def test_update_event_type(self):
        event = make_event()
        event.update_details(event_type=EventType.TRAVEL)
        assert event.event_type is EventType.TRAVEL

    def test_update_event_date(self):
        event = make_event()
        new_date = date(2031, 1, 1)
        event.update_details(event_date=new_date)
        assert event.event_date == new_date

    def test_update_venue(self):
        event = make_event()
        event.update_details(venue="New Venue")
        assert event.venue == "New Venue"

    def test_update_expected_guests(self):
        event = make_event()
        event.update_details(expected_guests=200)
        assert event.expected_guests == 200

    def test_update_total_budget(self):
        event = make_event()
        event.update_details(total_budget=Money(5000))
        assert event.total_budget == Money(5000)

    def test_update_multiple_fields_simultaneously(self):
        event = make_event()
        event.update_details(
            name="Multi Update",
            event_type=EventType.CORPORATE,
            expected_guests=100,
            total_budget=20000,
        )
        assert event.name == "Multi Update"
        assert event.event_type is EventType.CORPORATE
        assert event.expected_guests == 100
        assert event.total_budget == Money(20000)

    def test_update_preserves_unspecified_fields(self):
        event = make_event(
            name="Original",
            event_type=EventType.WEDDING,
            event_date=date(2030, 8, 1),
            venue="Original Venue",
            expected_guests=50,
            total_budget=10000,
        )
        event.update_details(name="Changed")
        assert event.name == "Changed"
        assert event.event_type is EventType.WEDDING
        assert event.event_date == date(2030, 8, 1)
        assert event.venue == "Original Venue"
        assert event.expected_guests == 50
        assert event.total_budget == Money(10000)

    def test_update_touches_updated_at(self):
        event = make_event()
        frozen = datetime(2025, 10, 1, 9, 0, 0, tzinfo=UTC)
        with freeze_time(frozen):
            event.update_details(name="Touch")
        assert event.updated_at == frozen

    def test_no_args_update_only_touches_timestamp(self):
        event = make_event()
        original_name = event.name
        frozen = datetime(2025, 11, 1, 9, 0, 0, tzinfo=UTC)
        with freeze_time(frozen):
            event.update_details()
        assert event.name == original_name
        assert event.updated_at == frozen

    def test_update_venue_to_empty_string_is_valid(self):
        event = make_event(venue="Somewhere")
        event.update_details(venue="")
        assert event.venue == ""

    def test_update_venue_to_none_means_no_change(self):
        event = make_event(venue="Somewhere")
        event.update_details()  # venue=None means no change
        assert event.venue == "Somewhere"


class TestUpdateDetailsRejection:
    """update_details must reject invalid operations."""

    def test_update_rejected_on_archived(self):
        event = make_event(status=EventStatus.ARCHIVED)
        with pytest.raises(EventInTerminalState, match="archived"):
            event.update_details(name="Nope")

    def test_update_rejected_on_cancelled(self):
        event = make_event(status=EventStatus.CANCELLED)
        with pytest.raises(EventInTerminalState, match="cancelled"):
            event.update_details(name="Nope")

    def test_update_rejected_on_deleted(self):
        event = make_event()
        event.soft_delete()
        with pytest.raises(InvalidEventState, match="deleted"):
            event.update_details(name="Nope")

    def test_update_rejects_invalid_name(self):
        event = make_event()
        with pytest.raises(InvalidEventDetails):
            event.update_details(name="")
        assert event.name == "Test Event"

    def test_update_rejects_negative_guests(self):
        event = make_event()
        with pytest.raises(InvalidEventDetails):
            event.update_details(expected_guests=-1)
        assert event.expected_guests == 0

    def test_update_rejects_negative_budget(self):
        event = make_event()
        with pytest.raises(InvalidEventDetails):
            event.update_details(total_budget=Money(-100))
        assert event.total_budget == Money(0)

    def test_update_rejects_non_event_type(self):
        """Passing a non-EventType value to update_details is rejected."""
        event = make_event()
        with pytest.raises(InvalidEventType):
            event.update_details(event_type=123)  # type: ignore[arg-type]
        assert event.event_type is EventType.WEDDING

    def test_update_accepts_dynamic_event_type(self):
        """Admin-created event types are accepted by the domain layer."""
        event = make_event()
        dynamic_type = EventType.from_value("festival")
        event.update_details(event_type=dynamic_type)
        assert str(event.event_type) == "festival"

    def test_update_rejects_long_venue(self):
        event = make_event()
        with pytest.raises(InvalidEventDetails):
            event.update_details(venue="x" * (MAX_VENUE_LENGTH + 1))
        assert event.venue is None


class TestUpdateDetailsAtomicity:
    """Failed updates must leave the aggregate completely unchanged."""

    def test_failed_update_preserves_all_fields(self):
        event = make_event(
            name="Original",
            event_type=EventType.WEDDING,
            expected_guests=50,
            total_budget=10000,
        )
        with pytest.raises(InvalidEventDetails):
            event.update_details(
                name="New Name",
                expected_guests=-1,  # This fails
            )
        assert event.name == "Original"
        assert event.expected_guests == 50
        assert event.total_budget == Money(10000)

    def test_failed_update_preserves_event_type(self):
        event = make_event(event_type=EventType.CORPORATE)
        with pytest.raises(InvalidEventDetails):
            event.update_details(
                event_type=EventType.WEDDING,
                name="",  # This fails
            )
        assert event.event_type is EventType.CORPORATE

    def test_failed_update_preserves_venue(self):
        event = make_event(venue="Original Venue")
        with pytest.raises(InvalidEventDetails):
            event.update_details(
                venue="New Venue",
                expected_guests=-1,  # This fails
            )
        assert event.venue == "Original Venue"

    def test_mass_assignment_rejected_on_invalid_field(self):
        """If any field in update_details is invalid, nothing changes."""
        event = make_event(name="Safe", expected_guests=10)
        with pytest.raises(InvalidEventDetails):
            event.update_details(
                name="Changed",
                expected_guests=-1,
            )
        assert event.name == "Safe"
        assert event.expected_guests == 10
