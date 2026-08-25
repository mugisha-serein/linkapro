"""Shared test factories for the domain/events/event bounded context.

Contains ONLY construction helpers.  Business assertions live in the
appropriate test module.
"""

import uuid
from datetime import UTC, date, datetime

from domain.events.event.entity import Event
from domain.events.event.value_objects import EventType


def uid() -> uuid.UUID:
    """Generate a deterministic-looking UUID for tests."""
    return uuid.uuid4()


def make_event(**overrides):
    """Build a valid Event via the constructor (no domain events recorded).

    Use this when testing construction, validation, or hydration paths.
    """
    defaults = {
        "id": uid(),
        "planner_id": uid(),
        "name": "Test Event",
        "event_type": EventType.WEDDING,
        "event_date": date(2025, 8, 1),
    }
    defaults.update(overrides)
    return Event(**defaults)


def make_created_event(**overrides):
    """Build an Event via the ``create`` factory (domain events recorded).

    Use this when testing domain event emission or the create path.
    """
    defaults = {
        "id": uid(),
        "planner_id": uid(),
        "name": "Created Event",
        "event_type": EventType.CORPORATE,
        "event_date": date(2025, 9, 1),
    }
    defaults.update(overrides)
    return Event.create(**defaults)


def frozen_now():
    """Return a fixed timezone-aware datetime for deterministic tests."""
    return datetime(2025, 6, 15, 12, 0, 0, tzinfo=UTC)
