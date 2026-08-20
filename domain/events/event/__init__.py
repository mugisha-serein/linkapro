"""Event aggregate.

Provides the core Event entity, value objects, errors, and the status
state machine for event lifecycle management.
"""

from domain.events.event.entity import Event
from domain.events.event.errors import EventNotFound, InvalidEventDetails
from domain.events.event.status import (
    EventStatus,
    InvalidStatusTransition,
    can_transition,
    validate_transition,
)
from domain.events.event.value_objects import EventType

__all__ = [
    "Event",
    "EventNotFound",
    "EventType",
    "EventStatus",
    "InvalidEventDetails",
    "InvalidStatusTransition",
    "can_transition",
    "validate_transition",
]
