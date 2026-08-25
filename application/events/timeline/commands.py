"""Commands for the timeline aggregate."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class AddTimelineBlockCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    title: str
    start_time: datetime
    end_time: datetime
    description: str | None = None
    location: str | None = None


@dataclass(frozen=True)
class UpdateTimelineBlockCommand:
    block_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
    title: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    description: str | None = None
    location: str | None = None
    order: int | None = None


@dataclass(frozen=True)
class DeleteTimelineBlockCommand:
    block_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
