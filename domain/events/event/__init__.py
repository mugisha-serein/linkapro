"""Event aggregate.

Provides the core Event entity, value objects, errors, and the status
state machine for event lifecycle management.
"""

from domain.events.event.entity import Event
from domain.events.event.errors import (
    EventAlreadyDeleted,
    EventInTerminalState,
    EventLocked,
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
)
from domain.events.event.value_objects import EventType

__all__ = [
    "Event",
    "EventAlreadyDeleted",
    "EventInTerminalState",
    "EventLocked",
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
