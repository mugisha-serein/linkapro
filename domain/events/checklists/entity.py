import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistPriority,
)
from domain.shared.utils import utc_now


@dataclass
class Checklist:
    """A checklist associated with an event."""

    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    due_date: date | None = None
    priority: ChecklistPriority = ChecklistPriority.MEDIUM
    assigned_to: str | None = None
    category: ChecklistCategory = ChecklistCategory.OTHER
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def rename(self, new_name: str) -> None:
        self.name = new_name
        self.updated_at = utc_now()

    def update_metadata(
        self,
        due_date: date | None = None,
        priority: ChecklistPriority | None = None,
        assigned_to: str | None = None,
        category: ChecklistCategory | None = None,
    ) -> None:
        changed = False
        if due_date is not None:
            self.due_date = due_date
            changed = True
        if priority is not None:
            self.priority = priority
            changed = True
        if assigned_to is not None:
            self.assigned_to = assigned_to
            changed = True
        if category is not None:
            self.category = category
            changed = True
        if changed:
            self.updated_at = utc_now()
