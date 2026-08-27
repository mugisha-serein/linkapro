"""DTOs for the collaboration application module.

DTO hierarchy:
  - CollaboratorDTO / CollaboratorInvitationDTO: full internal DTOs
  - VendorEventDTO / VendorTimelineBlockDTO: vendor-safe read-only DTOs

Vendor DTOs contain ONLY the fields vendors are allowed to see.
They never include budget, planner identity, internal metadata,
or any mutation-capable fields.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime


# ── Internal DTOs (owner/co_planner use) ───────────────────────────


@dataclass(frozen=True)
class CollaboratorDTO:
    """Represents an active collaboration relationship."""

    id: uuid.UUID
    event_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    vendor_profile_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class CollaboratorInvitationDTO:
    """Represents a pending invitation to collaborate.

    An invitation is NOT a collaboration.  A PENDING invitation does NOT
    grant event access.  Only an accepted/active collaboration grants
    co-planner access.
    """

    id: uuid.UUID
    event_id: uuid.UUID
    inviter_id: uuid.UUID
    invitee_id: uuid.UUID
    role: str
    vendor_profile_id: uuid.UUID | None
    status: str
    expires_at: datetime | None
    accepted_at: datetime | None
    declined_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime
    updated_at: datetime


# ── Vendor-safe DTOs (read-only) ───────────────────────────────────
#
# These are the ONLY DTOs exposed to vendors.  They contain ONLY
# the fields vendors are allowed to see:
#   - Event basic details (name, type, date, venue, guests)
#   - Timeline (dates, times, scheduling)
#
# Deliberately excluded from ALL vendor DTOs:
#   - total_budget, planner_id, planner_name
#   - is_deleted, template_version, deleted_at
#   - any internal metadata or audit fields
#   - guest data, checklist data, workspace data
#   - collaboration/invitation data


@dataclass(frozen=True)
class VendorEventDTO:
    """Vendor-safe event details.

    Contains ONLY the event fields vendors are allowed to see.
    No budget, no planner identity, no internal metadata.
    """

    id: uuid.UUID
    name: str
    event_type: str
    event_date: date
    venue: str | None
    expected_guests: int
    status: str
    country: str
    currency: str


@dataclass(frozen=True)
class VendorTimelineBlockDTO:
    """Vendor-safe timeline block.

    Contains ONLY the timeline fields vendors need for scheduling.
    No event_id (inferred from URL), no internal timestamps.
    """

    id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str
    location: str
    order: int
