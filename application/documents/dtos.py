import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ExportJobDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    export_type: str
    status: str
    file_url: str | None
    error_message: str | None
    created_at: datetime
