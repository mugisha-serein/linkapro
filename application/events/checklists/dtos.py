import uuid
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class ChecklistDTO:
    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    due_date: date | None = None
    priority: str = "medium"
    assigned_to: str | None = None
    category: str = "other"


@dataclass(frozen=True)
class ChecklistItemDTO:
    id: uuid.UUID
    checklist_id: uuid.UUID
    description: str
    status: str
    due_date: date | None
    assigned_to: str | None
    order: int
