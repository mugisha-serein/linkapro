"""Tests for Event field validation rules.

Responsibility: Every field on Event has specific validation constraints.
These tests verify boundary values, type checks, and rejection of invalid data.
"""

import uuid
from datetime import UTC, date, datetime

import pytest

from domain.events.event.entity import (
    MAX_EXPECTED_GUESTS,
    MAX_NAME_LENGTH,
    MAX_VENUE_LENGTH,
    Event,
)
from domain.events.event.errors import InvalidEventDetails
from domain.events.event.value_objects import EventType
from domain.events.shared.money import Money

from .conftest import make_event

# ═══════════════════════════════════════════════════════════════════
# Name validation
# ═══════════════════════════════════════════════════════════════════


class TestNameValidation:
    def test_blank_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be blank"):
            make_event(name="")

    def test_whitespace_only_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be blank"):
            make_event(name="   ")

    def test_long_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not exceed"):
            make_event(name="x" * (MAX_NAME_LENGTH + 1))

    def test_max_length_name_accepted(self):
        event = make_event(name="x" * MAX_NAME_LENGTH)
        assert event.name == "x" * MAX_NAME_LENGTH

    def test_single_character_name_accepted(self):
        event = make_event(name="a")
        assert event.name == "a"

    def test_non_string_name_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be blank"):
            make_event(name=123)  # type: ignore[arg-type]


# ═══════════════════════════════════════════════════════════════════
# Expected guests validation
# ═══════════════════════════════════════════════════════════════════


class TestExpectedGuestsValidation:
    def test_negative_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="greater than or equal to 0"):
            make_event(expected_guests=-1)

    def test_excessive_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not exceed"):
            make_event(expected_guests=MAX_EXPECTED_GUESTS + 1)

    def test_non_integer_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must be an integer"):
            make_event(expected_guests=10.5)  # type: ignore[arg-type]

    def test_string_guests_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must be an integer"):
            make_event(expected_guests="ten")  # type: ignore[arg-type]

    def test_zero_guests_accepted(self):
        event = make_event(expected_guests=0)
        assert event.expected_guests == 0

    def test_max_guests_accepted(self):
        event = make_event(expected_guests=MAX_EXPECTED_GUESTS)
        assert event.expected_guests == MAX_EXPECTED_GUESTS

    def test_single_guest_accepted(self):
        event = make_event(expected_guests=1)
        assert event.expected_guests == 1


# ═══════════════════════════════════════════════════════════════════
# Budget validation
# ═══════════════════════════════════════════════════════════════════


class TestBudgetValidation:
    def test_negative_budget_rejected(self):
        with pytest.raises(InvalidEventDetails, match="must not be negative"):
            make_event(total_budget=Money("-0.01"))

    def test_zero_budget_accepted(self):
        event = make_event(total_budget=Money(0))
        assert event.total_budget == Money(0)

    def test_large_budget_accepted(self):
        event = make_event(total_budget=Money("999999999.99"))
        assert event.total_budget == Money("999999999.99")

    def test_coercion_from_int(self):
        event = make_event(total_budget=5000)
        assert event.total_budget == Money(5000)

    def test_coercion_from_string(self):
        event = make_event(total_budget="1234.56")
        assert event.total_budget == Money("1234.56")

    def test_coercion_from_decimal(self):
        from decimal import Decimal

        event = make_event(total_budget=Decimal("999.99"))
        assert event.total_budget == Money("999.99")

    def test_float_coercion_via_string_path(self):
        event = make_event(total_budget=1000.50)
        assert event.total_budget == Money("1000.50")


# ═══════════════════════════════════════════════════════════════════
# Venue validation
# ═══════════════════════════════════════════════════════════════════


class TestVenueValidation:
    def test_venue_rejects_too_long(self):
        with pytest.raises(InvalidEventDetails, match="must not exceed"):
            make_event(venue="x" * (MAX_VENUE_LENGTH + 1))

    def test_venue_accepts_max_length(self):
        event = make_event(venue="x" * MAX_VENUE_LENGTH)
        assert len(event.venue) == MAX_VENUE_LENGTH

    def test_venue_accepts_none(self):
        event = make_event(venue=None)
        assert event.venue is None

    def test_venue_accepts_empty_string(self):
        event = make_event(venue="")
        assert event.venue == ""


# ═══════════════════════════════════════════════════════════════════
# Date and timezone validation
# ═══════════════════════════════════════════════════════════════════


class TestDateTimeValidation:
    def test_naive_created_at_rejected(self):
        with pytest.raises(InvalidEventDetails, match="created_at must be a timezone"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date=date(2025, 1, 1),
                created_at=datetime(2025, 1, 1),  # type: ignore[arg-type]  # noqa: DTZ001 - intentional naive datetime for validation test
            )

    def test_naive_updated_at_rejected(self):
        with pytest.raises(InvalidEventDetails, match="updated_at must be a timezone"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date=date(2025, 1, 1),
                updated_at=datetime(2025, 1, 1),  # type: ignore[arg-type]  # noqa: DTZ001 - intentional naive datetime for validation test
            )

    def test_event_date_rejects_string(self):
        with pytest.raises(InvalidEventDetails, match="event_date must be a date"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date="2025-01-01",  # type: ignore[arg-type]
            )

    def test_event_date_rejects_datetime(self):
        with pytest.raises(InvalidEventDetails, match="event_date must be a date"):
            Event(
                id=uuid.uuid4(),
                planner_id=uuid.uuid4(),
                name="Test",
                event_type=EventType.WEDDING,
                event_date=datetime(2025, 1, 1, tzinfo=UTC),  # type: ignore[arg-type]
            )
