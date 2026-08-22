"""Commands for the checklist aggregate."""

import uuid
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class CreateChecklistCommand:
    event_id: uuid.UUID
    name: str


@dataclass(frozen=True)
class AddChecklistItemCommand:
    checklist_id: uuid.UUID
    description: str
    due_date: date | None = None
    assigned_to: str | None = None


@dataclass(frozen=True)
class UpdateChecklistItemCommand:
    item_id: uuid.UUID
    description: str | None = None
    status: str | None = None
    due_date: date | None = None
    assigned_to: str | None = None
