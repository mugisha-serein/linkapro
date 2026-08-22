"""Commands for the invitation application module."""

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class SendInvitationCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    guest_id: uuid.UUID


@dataclass(frozen=True)
class SendBulkInvitationsCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class SendReminderCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    guest_id: uuid.UUID


@dataclass(frozen=True)
class SendBulkRemindersCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class RecordRsvpCommand:
    guest_id: uuid.UUID
    rsvp_token: str
    response: str  # "accepted", "declined", "maybe"
