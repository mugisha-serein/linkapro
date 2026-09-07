"""EventVendorAssignment domain entity.

Represents the assignment of a vendor to an event. This is a relationship
entity — it links an event to a vendor profile with status tracking.

Lifecycle:
    SHORTLISTED → CONTACTED → BOOKED
    SHORTLISTED → REJECTED
    CONTACTED → BOOKED
    CONTACTED → REJECTED

Business rules:
    - Only the event owner or co_planner can assign/remove vendors.
    - Vendors cannot assign themselves.
    - An event can only have one assignment per vendor (unique constraint).
    - Assignment status changes follow the defined state machine.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from domain.events.shared.utils import utc_now


class VendorAssignmentStatus(str, Enum):
    SHORTLISTED = "shortlisted"
    CONTACTED = "contacted"
    BOOKED = "booked"
    REJECTED = "rejected"


# Allowed transitions: source → set of valid targets.
_ASSIGNMENT_TRANSITIONS: dict[VendorAssignmentStatus, set[VendorAssignmentStatus]] = {
    VendorAssignmentStatus.SHORTLISTED: {
        VendorAssignmentStatus.CONTACTED,
        VendorAssignmentStatus.BOOKED,
        VendorAssignmentStatus.REJECTED,
    },
    VendorAssignmentStatus.CONTACTED: {
        VendorAssignmentStatus.BOOKED,
        VendorAssignmentStatus.REJECTED,
    },
    VendorAssignmentStatus.BOOKED: set(),  # terminal
    VendorAssignmentStatus.REJECTED: set(),  # terminal
}


class InvalidVendorAssignmentTransition(Exception):
    """Raised when a status transition is not allowed."""


class VendorAssignmentNotFound(Exception):
    """Raised when a vendor assignment cannot be found."""


class DuplicateVendorAssignment(Exception):
    """Raised when a vendor is already assigned to the event."""


def validate_assignment_transition(
    current: VendorAssignmentStatus, target: VendorAssignmentStatus
) -> None:
    """Raise if the transition is not allowed."""
    if target not in _ASSIGNMENT_TRANSITIONS.get(current, set()):
        allowed = [s.value for s in _ASSIGNMENT_TRANSITIONS.get(current, set())]
        raise InvalidVendorAssignmentTransition(
            f"Cannot transition vendor assignment from '{current.value}' "
            f"to '{target.value}'. Allowed: {allowed}"
        )


@dataclass
class EventVendorAssignment:
    """An assignment of a vendor to an event workspace."""

    id: uuid.UUID
    event_id: uuid.UUID
    vendor_id: uuid.UUID
    status: VendorAssignmentStatus = VendorAssignmentStatus.SHORTLISTED
    notes: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    # Read-only vendor display fields, populated by repository hydration.
    # These are NOT part of the write contract — they exist solely to
    # avoid N+1 queries in the response serializer.
    vendor_business_name: str = ""
    vendor_category: str = ""
    vendor_service_area: str = ""

    def transition_status(self, target: VendorAssignmentStatus) -> None:
        """Validate and apply a status transition."""
        validate_assignment_transition(self.status, target)
        self.status = target
        self.updated_at = utc_now()

    def update_notes(self, notes: str | None) -> None:
        """Update the notes field."""
        self.notes = notes
        self.updated_at = utc_now()
