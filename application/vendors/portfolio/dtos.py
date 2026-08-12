from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class PortfolioImageDTO:
    id: uuid.UUID
    vendor_id: uuid.UUID
    secure_url: str
    caption: str | None
    order: int
    media_type: str
    upload_status: str
    quality_status: str
    visibility_status: str
    is_active: bool
    version: int
    upload_error: str | None = None
    failure_reason: str | None = None
    rejection_reason: str | None = None
    original_filename: str | None = None
    mime_type: str = ""
    file_size: int = 0
    local_preview_url: str | None = None
    cloudinary_public_id: str | None = None
    cloudinary_secure_url: str | None = None
    width: int | None = None
    height: int | None = None
    duration_seconds: int | None = None
    analyzer_score: int | None = None
    analyzer_summary: str | None = None
    is_deleted: bool = False
    deleted_at: datetime | None = None
