import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from domain.events.checklists.errors import InvalidChecklistItem
from domain.events.checklists.value_objects import (
    ChecklistCategory,
    ChecklistPriority,
)
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_CHECKLIST_NAME_LENGTH = 200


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

    def __post_init__(self) -> None:
        self._validate_name(self.name)

    def rename(self, new_name: str) -> None:
        self._validate_name(new_name)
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
            if not isinstance(due_date, date) or isinstance(due_date, datetime):
                raise InvalidChecklistItem("Due date must be a date, not a datetime")
            self.due_date = due_date
            changed = True
        if priority is not None:
            if not isinstance(priority, ChecklistPriority):
                raise InvalidChecklistItem(
                    f"Priority must be a valid ChecklistPriority, "
                    f"got {type(priority).__name__}"
                )
            self.priority = priority
            changed = True
        if assigned_to is not None:
            self.assigned_to = assigned_to
            changed = True
        if category is not None:
            if not isinstance(category, ChecklistCategory):
                raise InvalidChecklistItem(
                    f"Category must be a valid ChecklistCategory, "
                    f"got {type(category).__name__}"
                )
            self.category = category
            changed = True
        if changed:
            self.updated_at = utc_now()

    @staticmethod
    def _validate_name(name: str) -> None:
        if not isinstance(name, str) or not name.strip():
            raise InvalidChecklistItem("Checklist name must not be blank")
        if len(name) > MAX_CHECKLIST_NAME_LENGTH:
            raise InvalidChecklistItem(
                f"Checklist name must not exceed {MAX_CHECKLIST_NAME_LENGTH} characters"
            )
