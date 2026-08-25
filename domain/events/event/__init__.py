"""Event aggregate.

Provides the core Event entity, value objects, errors, and the status
state machine for event lifecycle management.
"""

from domain.events.event.entity import Event
from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventNotDeleted,
    EventNotFound,
    InvalidEventDetails,
    InvalidEventState,
    InvalidEventType,
    InvalidStatusTransition,
    UnauthorizedMutation,
)
from domain.events.event.status import (
    EventStatus,
    can_transition,
    validate_transition,
)  # InvalidStatusTransition re-exported from errors above.
from domain.events.event.value_objects import EventType

# Re-export for convenience — these are the public API of this package.
__all__ = [
    "Event",
    "EventAlreadyDeleted",
    "EventInTerminalState",
    "EventNotDeleted",
    "EventNotFound",
    "EventStatus",
    "EventType",
    "InvalidEventDetails",
    "InvalidEventState",
    "InvalidEventType",
    "InvalidStatusTransition",
    "UnauthorizedMutation",
    "can_transition",
    "validate_transition",
]
