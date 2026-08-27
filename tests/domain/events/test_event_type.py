"""Tests for the EventType value object.

Responsibility: EventType supports the four built-in types plus any
dynamic type configured by an admin through EventTypeConfig.
"""

import pytest

from domain.events.event.errors import InvalidEventType
from domain.events.event.value_objects import EventType


class TestEventTypeBuiltInMembers:
    """Built-in members are well-known constants."""

    def test_known_members_are_valid_strings(self):
        assert EventType.WEDDING == "wedding"
        assert EventType.TRAVEL == "travel"
        assert EventType.CORPORATE == "corporate"
        assert EventType.OTHER == "other"

    def test_enum_is_str_subclass(self):
        for member in EventType:
            assert isinstance(member, str)

    def test_exact_four_built_in_members(self):
        assert len(EventType) == 4

    def test_members_match_allowed_values(self):
        assert EventType.allowed_values() == frozenset(
            {"wedding", "travel", "corporate", "other"}
        )

    def test_allowed_values_is_frozen(self):
        result = EventType.allowed_values()
        assert isinstance(result, frozenset)

    def test_allowed_values_cannot_be_mutated(self):
        result = EventType.allowed_values()
        with pytest.raises(AttributeError):
            result.add("hacked")

    def test_built_in_types_still_work(self):
        """Built-in members resolve to their enum constants."""
        assert EventType.from_value("wedding") is EventType.WEDDING
        assert EventType.from_value("travel") is EventType.TRAVEL
        assert EventType.from_value("corporate") is EventType.CORPORATE
        assert EventType.from_value("other") is EventType.OTHER


class TestEventTypeFromValue:
    """from_value is the sanctioned conversion from external input."""

    def test_from_value_returns_correct_member(self):
        assert EventType.from_value("wedding") is EventType.WEDDING
        assert EventType.from_value("travel") is EventType.TRAVEL
        assert EventType.from_value("corporate") is EventType.CORPORATE

    def test_from_value_accepts_admin_created_type(self):
        """Admin-created types (e.g. 'concert') are accepted by the domain.
        Active-type validation happens at the serializer layer."""
        result = EventType.from_value("concert")
        assert str(result) == "concert"

    def test_from_value_accepts_long_string(self):
        """Long admin-created codes are accepted at the domain level."""
        result = EventType.from_value("x" * 1000)
        assert str(result) == "x" * 1000

    def test_from_value_accepts_special_characters(self):
        """Admin codes with special characters are accepted at domain level.
        The slug field on EventTypeConfig already enforces valid slugs."""
        result = EventType.from_value("wedding-ceremony")
        assert str(result) == "wedding-ceremony"

    def test_from_value_rejects_empty_string(self):
        with pytest.raises(InvalidEventType, match="must not be empty"):
            EventType.from_value("")

    def test_from_value_rejects_whitespace_only(self):
        with pytest.raises(InvalidEventType, match="must not be empty"):
            EventType.from_value("   ")

    def test_from_value_rejects_none(self):
        with pytest.raises(InvalidEventType, match="must not be empty"):
            EventType.from_value(None)

    def test_from_value_accepts_other_type(self):
        assert EventType.from_value("other") is EventType.OTHER


class TestEventTypeRejectionOfInvalidInputs:
    """Deliberately attempt to bypass EventType validation with non-string types."""

    @pytest.mark.parametrize(
        "bad_value",
        [
            "\n",
            "\t",
            "\r\n",
        ],
    )
    def test_rejects_whitespace_only(self, bad_value):
        with pytest.raises(InvalidEventType):
            EventType.from_value(bad_value)

    def test_rejects_integer_zero(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value(0)  # type: ignore[arg-type]

    def test_rejects_boolean_false(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value(False)  # type: ignore[arg-type]

    def test_rejects_list(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value(["wedding"])  # type: ignore[arg-type]

    def test_rejects_dict(self):
        with pytest.raises(InvalidEventType):
            EventType.from_value({"type": "wedding"})  # type: ignore[arg-type]
