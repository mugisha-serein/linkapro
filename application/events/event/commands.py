"""Commands for the event aggregate."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class CreateEventCommand:
    """Create an event.  Ownership is derived from actor_id."""

    actor_id: uuid.UUID
    name: str
    event_type: str
    event_date: date
    venue: str | None = None
    country: str | None = None
    currency: str | None = None
    expected_guests: int = 0
    total_budget: Decimal = Decimal("0.0")


@dataclass(frozen=True)
class UpdateEventCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    name: str | None = None
    event_type: str | None = None
    event_date: date | None = None
    venue: str | None = None
    country: str | None = None
    currency: str | None = None
    expected_guests: int | None = None
    total_budget: Decimal | None = None


@dataclass(frozen=True)
class TransitionEventStatusCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    target_status: str


@dataclass(frozen=True)
class DeleteEventCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
