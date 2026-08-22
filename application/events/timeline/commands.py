"""Commands for the timeline aggregate."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class AddTimelineBlockCommand:
    event_id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str | None = None
    location: str | None = None
