"""Event aggregate.

Provides the core Event entity, value objects, errors, and the status
state machine for event lifecycle management.
"""

from domain.events.event.entity import (
    Event,
    EventActivated,
    EventArchived,
    EventCancelled,
    EventCloned,
    EventCompleted,
    EventCreated,
    EventDeleted,
    EventRestored,
    EventUpdated,
)
from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventNotDeleted,
    EventNotFound,
    InvalidEventDate,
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
)
from domain.events.event.value_objects import EventType

# Re-export for convenience — these are the public API of this package.
__all__ = [
    "Event",
    "EventActivated",
    "EventAlreadyDeleted",
    "EventArchived",
    "EventCancelled",
    "EventCloned",
    "EventCompleted",
    "EventCreated",
    "EventDeleted",
    "EventInTerminalState",
    "EventNotDeleted",
    "EventNotFound",
    "EventRestored",
    "EventStatus",
    "EventUpdated",
    "EventType",
    "InvalidEventDate",
    "InvalidEventDetails",
    "InvalidEventState",
    "InvalidEventType",
    "InvalidStatusTransition",
    "UnauthorizedMutation",
    "can_transition",
    "validate_transition",
]
