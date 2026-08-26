"""Event aggregate.

No DRAFT status exists. All events are created as ACTIVE.
"""

from domain.events.event.entity import (
    Event,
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

__all__ = [
    "Event",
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
