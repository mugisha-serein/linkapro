"""DTOs for the collaboration application module."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CollaboratorDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    invited_by_id: uuid.UUID
    vendor_profile_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
