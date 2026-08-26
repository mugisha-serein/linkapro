"""Commands for the checklist aggregate."""

import uuid
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class CreateChecklistCommand:
    event_id: uuid.UUID
    actor_id: uuid.UUID
    name: str
    due_date: date  # Required
    priority: str = "medium"
    assigned_to: str | None = None
    category: str | None = None  # None → system resolves


@dataclass(frozen=True)
class UpdateChecklistCommand:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
    name: str | None = None
    due_date: date | None = None
    priority: str | None = None
    assigned_to: str | None = None
    category: str | None = None


@dataclass(frozen=True)
class CompleteChecklistCommand:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class DeleteChecklistCommand:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID


@dataclass(frozen=True)
class AddChecklistItemCommand:
    checklist_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
    description: str
    due_date: date | None = None
    assigned_to: str | None = None


@dataclass(frozen=True)
class UpdateChecklistItemCommand:
    item_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
    description: str | None = None
    status: str | None = None
    due_date: date | None = None
    assigned_to: str | None = None


@dataclass(frozen=True)
class DeleteChecklistItemCommand:
    item_id: uuid.UUID
    event_id: uuid.UUID
    actor_id: uuid.UUID
