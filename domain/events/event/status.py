"""Event lifecycle status with transition rules.

Valid transitions:
    draft → active
    active → completed
    active → cancelled
    completed → archived
    Any → cancelled (except archived)
"""

from enum import Enum


class EventStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"
    CANCELLED = "cancelled"


# Re-export individual members for convenient direct import.
ARCHIVED = EventStatus.ARCHIVED
CANCELLED = EventStatus.CANCELLED

# Allowed transitions: source → set of valid targets.
_TRANSITIONS: dict[EventStatus, set[EventStatus]] = {
    EventStatus.DRAFT: {EventStatus.ACTIVE, EventStatus.CANCELLED},
    EventStatus.ACTIVE: {EventStatus.COMPLETED, EventStatus.CANCELLED},
    EventStatus.COMPLETED: {EventStatus.ARCHIVED, EventStatus.CANCELLED},
    EventStatus.ARCHIVED: set(),
    EventStatus.CANCELLED: set(),
}


class InvalidStatusTransition(Exception):
    """Raised when a status transition is not allowed."""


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
