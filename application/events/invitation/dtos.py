"""DTOs for the invitation application module."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class InvitationDTO:
    id: uuid.UUID
    guest_id: uuid.UUID
    event_id: uuid.UUID
    status: str
    rsvp_token: str
    rsvp_response: str
    sent_at: datetime | None
    opened_at: datetime | None
    reminder_count: int
    max_reminders: int
    last_reminder_at: datetime | None
    token_expires_at: datetime
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RsvpResultDTO:
    invitation_id: uuid.UUID
    response: str
    status: str
