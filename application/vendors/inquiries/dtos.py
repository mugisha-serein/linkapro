from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class InquiryDTO:
    """Inquiry data returned to vendors.

    ``client_name`` and ``client_email`` are contact snapshots, not
    authorization identity fields.
    """

    id: uuid.UUID
    vendor_id: uuid.UUID
    client_name: str
    client_email: str
    client_phone: str | None
    message: str
    event_date: date | None
    is_read: bool
    created_at: datetime
    version: int
