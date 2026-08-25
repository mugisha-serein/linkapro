"""Event type value object.

EventType is a **closed**, developer-controlled enumeration.  Only
approved Rwanda-relevant event categories are permitted.  Unknown,
null, empty, or arbitrary user-created types are rejected at the
domain boundary.

Event types carry identity semantics only — they must not contain
persistence, permissions, scheduling, venue, budget, ticketing, or
notification logic.
"""

from enum import Enum


class EventType(str, Enum):
    """Closed set of approved event types.

    To add a new type, a developer must explicitly add a member here.
    This prevents application or interface code from introducing
    unsupported event types.
    """

    WEDDING = "wedding"
    TRAVEL = "travel"
    CORPORATE = "corporate"
    OTHER = "other"

    @classmethod
    def from_value(cls, value: str | None) -> "EventType":
        """Coerce a string to EventType, rejecting unknown values.

        Raises ``InvalidEventType`` for unknown, empty, or None values.
        This is the **only** sanctioned way to convert external input
        to an EventType.
        """
        from domain.events.event.errors import InvalidEventType

        if value is None or (isinstance(value, str) and not value.strip()):
            raise InvalidEventType("Event type must not be empty or None")

        try:
            return cls(value)
        except ValueError:
            allowed = ", ".join(sorted(cls.__members__.keys()))
            raise InvalidEventType(
                f"Invalid event type '{value}'. Allowed types: {allowed}"
            )

    @classmethod
    def allowed_values(cls) -> frozenset[str]:
        """Return the set of valid event type string values."""
        return frozenset(cls.__members__.values())
