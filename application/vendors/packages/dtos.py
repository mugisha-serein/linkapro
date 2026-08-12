from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class ServicePackageDTO:
    id: uuid.UUID
    vendor_id: uuid.UUID
    name: str
    description: str
    price: Decimal
    currency: str
    package_tier: str
    approval_status: str
    rejection_reason: str | None
    is_active: bool
    is_deleted: bool
    deleted_at: datetime | None
    last_approved_at: datetime | None
    last_vendor_public_edit_at: datetime | None
    next_vendor_edit_allowed_at: datetime | None
    version: int
