"""Commands for the event aggregate.

No DRAFT status exists. All events are created as ACTIVE.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class CreateEventCommand:
    """Create an event. Creates an ACTIVE event immediately."""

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


# ── Lifecycle commands ──────────────────────────────────────────────

@dataclass(frozen=True)
class CompleteEventCommand:
    """Transition ACTIVE → COMPLETED."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class CancelEventCommand:
    """Transition ACTIVE → CANCELLED."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class ArchiveEventCommand:
    """Transition COMPLETED → ARCHIVED."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class DeleteEventCommand:
    """Soft-delete an ACTIVE event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class RestoreEventCommand:
    """Restore a soft-deleted ACTIVE event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class CloneEventCommand:
    """Clone an event into a new ACTIVE event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    name: str | None = None
    event_date: date | None = None


# ── Legacy transition command (kept for bulk-status compat) ──────────

@dataclass(frozen=True)
class TransitionEventStatusCommand:
    """Generic status transition — used only by bulk-status endpoint."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    target_status: str
