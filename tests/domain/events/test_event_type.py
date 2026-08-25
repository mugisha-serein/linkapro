"""Tests for the EventType value object.

Responsibility: EventType is a closed, developer-controlled enumeration.
Only approved Rwanda-relevant event categories are permitted.
"""

import pytest

from domain.events.event.errors import InvalidEventType
from domain.events.event.value_objects import EventType


class TestEventTypeClosedEnum:
    """EventType is a closed set — adding a type requires a code change."""

    def test_known_members_are_valid_strings(self):
        assert EventType.WEDDING == "wedding"
        assert EventType.TRAVEL == "travel"
        assert EventType.CORPORATE == "corporate"

    def test_enum_is_str_subclass(self):
        for member in EventType:
            assert isinstance(member, str)

    def test_exact_three_members(self):
        assert len(EventType) == 3

    def test_members_match_allowed_values(self):
        assert EventType.allowed_values() == frozenset(
            {"wedding", "travel", "corporate"}
        )

    def test_allowed_values_is_frozen(self):
        result = EventType.allowed_values()
        assert isinstance(result, frozenset)

    def test_allowed_values_cannot_be_mutated(self):
        result = EventType.allowed_values()
        with pytest.raises(AttributeError):
            result.add("hacked")

    def test_new_member_requires_code_change(self):
        """Adding a type requires modifying the enum definition — proves closure."""
        assert not hasattr(EventType, "FESTIVAL")
        assert not hasattr(EventType, "PARTY")
        assert not hasattr(EventType, "OTHER")


class TestEventTypeFromValue:
    """from_value is the sanctioned conversion from external input."""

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

    def test_from_value_is_case_sensitive(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value("Wedding")

    def test_from_value_rejects_long_string(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value("x" * 1000)

    def test_from_value_rejects_special_characters(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value("wedding<script>")


class TestEventTypeRejectionOfInvalidInputs:
    """Deliberately attempt to bypass EventType validation with non-string types."""

    @pytest.mark.parametrize(
        "bad_value",
        [
            "WEDDING",
            " Wedding ",
            "wedding ",
            " wedding",
            "weDding",
            "123",
            "true",
            "null",
            "undefined",
            "\n",
            "\t",
            "\r\n",
        ],
    )
    def test_rejects_case_variants_and_whitespace(self, bad_value):
        with pytest.raises(InvalidEventType):
            EventType.from_value(bad_value)

    def test_rejects_integer_zero(self):
        with pytest.raises((InvalidEventType, TypeError)):
            EventType.from_value(0)  # type: ignore[arg-type]

    def test_rejects_boolean_false(self):
        with pytest.raises((InvalidEventType, TypeError)):
            EventType.from_value(False)  # type: ignore[arg-type]

    def test_rejects_list(self):
        with pytest.raises((InvalidEventType, TypeError)):
            EventType.from_value(["wedding"])  # type: ignore[arg-type]

    def test_rejects_dict(self):
        with pytest.raises((InvalidEventType, TypeError)):
            EventType.from_value({"type": "wedding"})  # type: ignore[arg-type]
