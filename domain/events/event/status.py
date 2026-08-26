"""Event lifecycle status with transition rules.

No DRAFT status exists. All events are created as ACTIVE.

Valid transitions:
    ACTIVE → COMPLETED   (automatic when event_date has passed, or manual)
    ACTIVE → CANCELLED
    ACTIVE → DELETED     (soft delete)

    COMPLETED → ARCHIVED

Terminal states (no transitions out):
    CANCELLED
    ARCHIVED

Deleted is NOT a lifecycle status — it is a separate aggregate concern.
"""

from enum import Enum

from domain.events.event.errors import InvalidStatusTransition


class EventStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"
    CANCELLED = "cancelled"


# Allowed transitions: source → set of valid targets.
_TRANSITIONS: dict[EventStatus, set[EventStatus]] = {
    EventStatus.ACTIVE: {EventStatus.COMPLETED, EventStatus.CANCELLED},
    EventStatus.COMPLETED: {EventStatus.ARCHIVED},
    EventStatus.ARCHIVED: set(),
    EventStatus.CANCELLED: set(),
}


def validate_transition(current: EventStatus, target: EventStatus) -> None:
    """Raise InvalidStatusTransition if the transition is not allowed."""
    if target not in _TRANSITIONS.get(current, set()):
        raise InvalidStatusTransition(
            f"Cannot transition from '{current.value}' to '{target.value}'. "
            f"Allowed: {[s.value for s in _TRANSITIONS.get(current, set())]}"
        )


def can_transition(current: EventStatus, target: EventStatus) -> bool:
    """Return True if the transition is allowed."""
    return target in _TRANSITIONS.get(current, set())
