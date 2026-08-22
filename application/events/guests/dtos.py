import uuid
from dataclasses import dataclass, field
from datetime import datetime

from domain.shared.utils import utc_now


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
    created_at: datetime = field(default_factory=utc_now)
