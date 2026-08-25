"""Commands for the event aggregate.

Every mutation command requires actor_id for authorization.
Client-controlled fields like planner_id, owner_id, status, is_deleted
are never accepted.
"""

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


# ── Lifecycle commands ──────────────────────────────────────────────

@dataclass(frozen=True)
class ActivateEventCommand:
    """Transition event from DRAFT → ACTIVE."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class CompleteEventCommand:
    """Transition event from ACTIVE → COMPLETED."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class CancelEventCommand:
    """Transition event from DRAFT → CANCELLED."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class ArchiveEventCommand:
    """Transition event from COMPLETED → ARCHIVED."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class DeleteEventCommand:
    """Soft-delete a DRAFT event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class RestoreEventCommand:
    """Restore a soft-deleted DRAFT event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class CloneEventCommand:
    """Clone an event into a new DRAFT event."""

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
