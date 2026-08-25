"""Domain events raised by the invitation aggregate."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class InvitationSent:
    """Raised when an invitation email is dispatched."""

    guest_id: uuid.UUID
    event_id: uuid.UUID
    guest_email: str
    occurred_at: datetime


@dataclass(frozen=True)
class ReminderSent:
    """Raised when a reminder email is dispatched."""

    guest_id: uuid.UUID
    event_id: uuid.UUID
    reminder_number: int
    occurred_at: datetime


@dataclass(frozen=True)
class RsvpReceived:
    """Raised when a guest submits their RSVP response."""

    guest_id: uuid.UUID
    event_id: uuid.UUID
    response: str
    occurred_at: datetime


@dataclass(frozen=True)
class InvitationBounced:
    """Raised when an invitation email bounces."""

    guest_id: uuid.UUID
    event_id: uuid.UUID
    guest_email: str
    occurred_at: datetime
