"""Commands for event vendor assignment operations."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class AssignVendorCommand:
    """Assign a vendor to an event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID
    vendor_id: uuid.UUID
    notes: str | None = None


@dataclass(frozen=True)
class UpdateVendorAssignmentCommand:
    """Update a vendor assignment's status or notes."""

    assignment_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
    status: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class RemoveVendorAssignmentCommand:
    """Remove a vendor assignment from an event."""

    assignment_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class ListVendorAssignmentsQuery:
    """List all vendor assignments for an event."""

    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class CountVendorsLinkedQuery:
    """Count distinct vendors linked to a planner's events."""

    planner_id: uuid.UUID
