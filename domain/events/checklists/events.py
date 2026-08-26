import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ChecklistCreated:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class ChecklistUpdated:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class ChecklistCompleted:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    completed_by: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class ChecklistMarkedOverdue:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class ChecklistDeleted:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    occurred_at: datetime


@dataclass(frozen=True)
class ChecklistCategoryDetermined:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    category: str
    occurred_at: datetime
