import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from domain.events.checklists.errors import InvalidChecklistItem
from domain.events.checklists.value_objects import (
    ChecklistItemStatus,
)
from domain.events.checklists.value_objects import (
    validate_transition as _validate_transition,
)
from domain.shared.utils import utc_now

# ── Constants ──────────────────────────────────────────────────────

MAX_DESCRIPTION_LENGTH = 1000
MAX_NAME_LENGTH = 200


@dataclass
class ChecklistItem:
    """Individual task within a checklist."""

    id: uuid.UUID
    checklist_id: uuid.UUID
    description: str
    status: ChecklistItemStatus = ChecklistItemStatus.PENDING
    due_date: date | None = None
    assigned_to: str | None = None
    order: int = 0
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        self._validate_description(self.description)
        self._validate_order(self.order)

    def mark_completed(self) -> None:
        _validate_transition(self.status, ChecklistItemStatus.COMPLETED)
        self.status = ChecklistItemStatus.COMPLETED
        self.updated_at = utc_now()

    def mark_in_progress(self) -> None:
        _validate_transition(self.status, ChecklistItemStatus.IN_PROGRESS)
        self.status = ChecklistItemStatus.IN_PROGRESS
        self.updated_at = utc_now()

    def mark_blocked(self) -> None:
        """Mark this item as blocked (valid from pending or in_progress)."""
        _validate_transition(self.status, ChecklistItemStatus.BLOCKED)
        self.status = ChecklistItemStatus.BLOCKED
        self.updated_at = utc_now()

    def unblock(self) -> None:
        """Move a blocked item back to pending."""
        _validate_transition(self.status, ChecklistItemStatus.PENDING)
        self.status = ChecklistItemStatus.PENDING
        self.updated_at = utc_now()

    def update(
        self, description: str | None = None, due_date: date | None = None
    ) -> None:
        changed = False
        if description is not None:
            self._validate_description(description)
            self.description = description
            changed = True
        if due_date is not None:
            if not isinstance(due_date, date) or isinstance(due_date, datetime):
                raise InvalidChecklistItem("Due date must be a date")
            self.due_date = due_date
            changed = True
        if changed:
            self.updated_at = utc_now()

    def update_description(self, new_desc: str) -> None:
        self._validate_description(new_desc)
        self.description = new_desc
        self.updated_at = utc_now()

    @staticmethod
    def _validate_description(description: str) -> None:
        if not isinstance(description, str) or not description.strip():
            raise InvalidChecklistItem("Checklist item description must not be blank")
        if len(description) > MAX_DESCRIPTION_LENGTH:
            raise InvalidChecklistItem(
                f"Checklist item description must not exceed "
                f"{MAX_DESCRIPTION_LENGTH} characters"
            )

    @staticmethod
    def _validate_order(order: int) -> None:
        if not isinstance(order, int):
            raise InvalidChecklistItem("Order must be an integer")
        if order < 0:
            raise InvalidChecklistItem("Order must not be negative")
        if order > 10_000:
            raise InvalidChecklistItem("Order must not exceed 10,000")
