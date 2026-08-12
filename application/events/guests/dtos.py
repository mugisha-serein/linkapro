import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class GuestEntryDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    rsvp_status: str
    dietary_restrictions: list[str]
    plus_one: bool
    table_assignment: str | None
    notes: str | None
