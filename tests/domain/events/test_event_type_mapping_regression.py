"""Regression tests for EventType direct construction from raw database strings.

Bug context: The event listing API crashed with ValueError when _to_domain()
called EventType("other") because the enum only had WEDDING, TRAVEL, CORPORATE.
Events with event_type='other' in the database killed the entire listing.

These tests verify that every known EventType can be constructed directly
from its raw string value, exactly as _to_domain() does.

Dynamic types (admin-created via EventTypeConfig) are also accepted by the
domain layer.  Active-type validation happens at the serializer layer.
"""

import pytest

from domain.events.event.value_objects import EventType


class TestEventTypeDirectConstruction:
    """EventType(str) must work for every enum member — this is what _to_domain uses."""

    def test_wedding_from_raw_string(self):
        assert EventType("wedding") is EventType.WEDDING

    def test_travel_from_raw_string(self):
        assert EventType("travel") is EventType.TRAVEL

    def test_corporate_from_raw_string(self):
        assert EventType("corporate") is EventType.CORPORATE

    def test_other_from_raw_string(self):
        """Regression: EventType("other") must not raise ValueError."""
        assert EventType("other") is EventType.OTHER

    def test_all_members_constructable_from_value(self):
        """Every enum member must be round-trippable through str(value)."""
        for member in EventType:
            assert EventType(member.value) is member

    def test_dynamic_type_is_accepted(self):
        """Admin-created types resolve via _missing_ — no longer raise ValueError."""
        result = EventType("festival")
        assert str(result) == "festival"

    def test_empty_string_raises_valueerror(self):
        with pytest.raises(ValueError):
            EventType("")

    def test_case_sensitive(self):
        """Uppercase or mixed-case values are not built-in members.
        They still resolve via _missing_ but don't match any constant."""
        result = EventType("Wedding")
        assert str(result) == "Wedding"
        assert result is not EventType.WEDDING
