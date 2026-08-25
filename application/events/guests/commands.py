"""Commands for the guest aggregate."""

import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AddGuestCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    dietary_restrictions: list[str] = field(default_factory=list)
    plus_one: bool = False
    notes: str | None = None


@dataclass(frozen=True)
class UpdateGuestCommand:
    guest_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
    full_name: str | None = None
    email: str | None = None
    phone: str | None = None
    rsvp_status: str | None = None
    dietary_restrictions: list[str] | None = None
    plus_one: bool | None = None
    table_assignment: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class DeleteGuestCommand:
    guest_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
