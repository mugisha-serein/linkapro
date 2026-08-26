import uuid
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class ChecklistDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    due_date: date
    priority: str = "medium"
    assigned_to: str | None = None
    category: str = "other"
    status: str = "pending"
    completed_at: datetime | None = None
    completed_by: str | None = None
    is_deleted: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class ChecklistItemDTO:
    id: uuid.UUID
    checklist_id: uuid.UUID
    description: str
    status: str
    due_date: date | None
    assigned_to: str | None
    order: int
