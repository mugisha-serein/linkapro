"""Tests for Event date validation during creation.

Business rule: event_date must not be in the past.
    yesterday  → reject
    today      → allow
    tomorrow   → allow

The domain enforces this rule independently of any client-side validation.
Tests use freezegun to control the perceived current date.
"""

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from freezegun import freeze_time

from domain.events.event.entity import Event
from domain.events.event.errors import InvalidEventDate, InvalidEventDetails
from domain.events.event.value_objects import EventType


def _create_event(**overrides):
    """Helper: build an Event via the create factory."""
    defaults = {
        "id": uuid.uuid4(),
        "planner_id": uuid.uuid4(),
        "name": "Test Event",
        "event_type": EventType.WEDDING,
        "event_date": date(2030, 1, 1),
    }
    defaults.update(overrides)
    return Event.create(**defaults)


class TestEventDateValidation:
    """event_date must be today or in the future."""

    @freeze_time("2025-06-15")
    def test_past_date_rejected(self):
        with pytest.raises(InvalidEventDate, match="in the past"):
            _create_event(event_date=date(2025, 6, 14))

    @freeze_time("2025-06-15")
    def test_yesterday_rejected(self):
        with pytest.raises(InvalidEventDate, match="in the past"):
            _create_event(event_date=date(2025, 6, 14))

    @freeze_time("2025-06-15")
    def test_today_accepted(self):
        event = _create_event(event_date=date(2025, 6, 15))
        assert event.event_date == date(2025, 6, 15)

    @freeze_time("2025-06-15")
    def test_tomorrow_accepted(self):
        event = _create_event(event_date=date(2025, 6, 16))
        assert event.event_date == date(2025, 6, 16)

    @freeze_time("2025-06-15")
    def test_far_future_accepted(self):
        event = _create_event(event_date=date(2030, 12, 31))
        assert event.event_date == date(2030, 12, 31)

    @freeze_time("2025-06-15 12:00:00", tz_offset=0)
    def test_past_date_rejected_with_time_frozen(self):
        """Even with a specific time, yesterday's date is still rejected."""
        with pytest.raises(InvalidEventDate, match="in the past"):
            _create_event(event_date=date(2025, 6, 14))

    @freeze_time("2025-06-15")
    def test_datetime_rejected_not_date(self):
        """datetime objects must not be accepted as event_date."""
        with pytest.raises(InvalidEventDetails, match="must be a date"):
            _create_event(event_date=datetime(2025, 6, 15, tzinfo=UTC))

    @freeze_time("2025-06-15")
    def test_string_rejected_not_date(self):
        with pytest.raises(InvalidEventDetails, match="must be a date"):
            _create_event(event_date="2025-06-15")  # type: ignore[arg-type]

    @freeze_time("2025-06-15")
    def test_error_message_includes_date_and_earliest(self):
        """Error message should be helpful: show the rejected date and the earliest allowed."""
        with pytest.raises(InvalidEventDate, match="2025-06-14"):
            _create_event(event_date=date(2025, 6, 14))

    @freeze_time("2025-06-15")
    def test_error_message_includes_today_as_earliest(self):
        with pytest.raises(InvalidEventDate, match="2025-06-15"):
            _create_event(event_date=date(2025, 6, 14))


class TestEventDateOnUpdate:
    """update_details must also enforce the no-past-date rule."""

    @freeze_time("2025-06-15")
    def test_update_to_past_date_rejected(self):
        event = _create_event(event_date=date(2025, 6, 20))
        with pytest.raises(InvalidEventDate, match="in the past"):
            event.update_details(event_date=date(2025, 6, 10))
        # Original date must be preserved
        assert event.event_date == date(2025, 6, 20)

    @freeze_time("2025-06-15")
    def test_update_to_today_accepted(self):
        event = _create_event(event_date=date(2025, 6, 20))
        event.update_details(event_date=date(2025, 6, 15))
        assert event.event_date == date(2025, 6, 15)

    @freeze_time("2025-06-15")
    def test_update_to_future_accepted(self):
        event = _create_event(event_date=date(2025, 6, 20))
        event.update_details(event_date=date(2025, 12, 25))
        assert event.event_date == date(2025, 12, 25)


class TestEventDateBoundary:
    """Edge cases around the date boundary."""

    @freeze_time("2025-06-15")
    def test_one_day_before_rejected(self):
        with pytest.raises(InvalidEventDate):
            _create_event(event_date=date(2025, 6, 14))

    @freeze_time("2025-06-15")
    def test_exactly_today_accepted(self):
        event = _create_event(event_date=date(2025, 6, 15))
        assert event.event_date == date(2025, 6, 15)

    @freeze_time("2025-06-15")
    def test_one_day_after_accepted(self):
        event = _create_event(event_date=date(2025, 6, 16))
        assert event.event_date == date(2025, 6, 16)

    @freeze_time("2025-12-31")
    def test_new_year_eve_rejected_if_past(self):
        with pytest.raises(InvalidEventDate):
            _create_event(event_date=date(2025, 12, 30))

    @freeze_time("2025-12-31")
    def test_new_years_day_accepted(self):
        event = _create_event(event_date=date(2026, 1, 1))
        assert event.event_date == date(2026, 1, 1)
