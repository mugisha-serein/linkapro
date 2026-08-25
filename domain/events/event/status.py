"""Event lifecycle status with transition rules.

Valid transitions per the authoritative lifecycle matrix:
    DRAFT  → ACTIVE
    DRAFT  → CANCELLED
    ACTIVE → COMPLETED
    COMPLETED → ARCHIVED

Terminal states (no transitions out):
    CANCELLED
    ARCHIVED

Deleted is NOT a lifecycle status — it is a separate aggregate concern.
"""

from enum import Enum

from domain.events.event.errors import InvalidStatusTransition


class EventStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"
    CANCELLED = "cancelled"


# Allowed transitions: source → set of valid targets.
_TRANSITIONS: dict[EventStatus, set[EventStatus]] = {
    EventStatus.DRAFT: {EventStatus.ACTIVE, EventStatus.CANCELLED},
    EventStatus.ACTIVE: {EventStatus.COMPLETED},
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
