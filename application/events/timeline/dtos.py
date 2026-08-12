import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TimelineBlockDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str | None
    location: str | None
    order: int
