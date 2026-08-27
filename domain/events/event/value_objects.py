"""Event type value object.

EventType supports the original four built-in types plus any
dynamic type configured through EventTypeConfig by an admin.
The built-in members serve as well-known constants; the
``from_value`` factory also accepts arbitrary non-empty strings
so that admin-created event types work end-to-end.

Validation of whether a type is *active* happens at the
interface / serializer layer via ``EventTypeConfig.active_codes()``.
The domain layer only ensures the value is non-empty.

Event types carry identity semantics only — they must not contain
persistence, permissions, scheduling, venue, budget, ticketing, or
notification logic.
"""

from enum import Enum


class EventType(str, Enum):
    """Event type value object.

    Built-in members act as well-known constants and are kept for
    backward compatibility.  ``from_value`` also accepts any
    non-empty string so admin-created ``EventTypeConfig`` codes
    work without requiring a code change here.
    """

    WEDDING = "wedding"
    TRAVEL = "travel"
    CORPORATE = "corporate"
    OTHER = "other"

    def __str__(self) -> str:
        return self.value

    @classmethod
    def _missing_(cls, value: object) -> "EventType | None":
        """Allow dynamically created event types (admin-managed).

        When ``value`` is a non-empty string that isn't one of the
        built-in members, create a lightweight instance so the domain
        layer accepts it.  The ``from_value`` guard below still
        rejects ``None`` / empty strings.
        """
        if isinstance(value, str) and value.strip():
            obj = str.__new__(cls, value)
            obj._value_ = value
            obj._name_ = value  # needed by Enum.__str__
            return obj
        return None

    @classmethod
    def from_value(cls, value: object) -> "EventType":
        """Coerce a value to EventType, rejecting empty/None/non-string values.

        Known members (wedding, travel, …) resolve to their enum
        constants.  Admin-created codes resolve via ``_missing_``.
        Raises ``InvalidEventType`` for empty, None, or whitespace-only
        values.  Raises ``TypeError`` for non-string inputs.
        """
        from domain.events.event.errors import InvalidEventType

        if value is None or not isinstance(value, str):
            raise InvalidEventType("Event type must not be empty or None")
        if not value.strip():
            raise InvalidEventType("Event type must not be empty or None")

        return cls(value)

    @classmethod
    def allowed_values(cls) -> frozenset[str]:
        """Return the set of built-in event type string values."""
        return frozenset(cls.__members__.values())
