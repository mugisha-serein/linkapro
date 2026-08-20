"""Workspace domain entities — enforce business rules for workspace items.

These entities provide domain-level validation and status transition logic.
The interface layer persists them via Django ORM but should route mutations
through these entities to ensure invariants are enforced.
"""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from domain.events._shared.utils import utc_now
from domain.events.workspace.errors import (
    ConcurrencyConflict,
    StageNotFoundError,
    TaskNotFoundError,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    TimelineItemStatus,
    VendorRequirementStatus,
    validate_status_transition,
)


@dataclass
class EventStage:
    """A workflow stage within an event workspace."""

    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    slug: str
    description: str = ""
    status: str = StageStatus.NOT_STARTED.value
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def transition_status(self, new_status: str) -> None:
        """Validate and apply a status transition."""
        validate_status_transition(StageStatus, self.status, new_status)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()


@dataclass
class EventTask:
    """A task within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    title: str
    description: str = ""
    status: str = TaskStatus.PENDING.value
    due_date: date | None = None
    assigned_to: str = ""
    notes: str = ""
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def transition_status(self, new_status: str) -> None:
        """Validate and apply a status transition."""
        validate_status_transition(TaskStatus, self.status, new_status)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def assign(self, assignee: str) -> None:
        """Assign the task to someone."""
        self.assigned_to = assignee
        self.version += 1
        self.updated_at = utc_now()

    def set_due_date(self, due: date | None) -> None:
        """Set or clear the due date."""
        self.due_date = due
        self.version += 1
        self.updated_at = utc_now()


@dataclass
class EventBudgetItem:
    """A budget line within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    category: str
    item: str
    estimated_cost: float = 0.0
    actual_cost: float | None = None
    status: str = BudgetItemStatus.PLANNED.value
    notes: str = ""
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def transition_status(self, new_status: str) -> None:
        """Validate and apply a status transition."""
        validate_status_transition(BudgetItemStatus, self.status, new_status)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def record_actual_cost(self, cost: float) -> None:
        """Record the actual cost (e.g. after payment)."""
        self.actual_cost = cost
        self.version += 1
        self.updated_at = utc_now()


@dataclass
class EventVendorRequirement:
    """A vendor requirement within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    category: str
    title: str
    description: str = ""
    minimum_budget: float | None = None
    maximum_budget: float | None = None
    status: str = VendorRequirementStatus.OPEN.value
    notes: str = ""
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def transition_status(self, new_status: str) -> None:
        """Validate and apply a status transition."""
        validate_status_transition(VendorRequirementStatus, self.status, new_status)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()


@dataclass
class EventTimelineItem:
    """A scheduled item on the event timeline."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None = None
    title: str = ""
    scheduled_at: datetime | None = None
    location: str = ""
    description: str = ""
    status: str = TimelineItemStatus.PLANNED.value
    order: int = 0
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def transition_status(self, new_status: str) -> None:
        """Validate and apply a status transition."""
        validate_status_transition(TimelineItemStatus, self.status, new_status)
        self.status = new_status
        self.version += 1
        self.updated_at = utc_now()

    def schedule(self, at: datetime) -> None:
        """Set the scheduled time."""
        self.scheduled_at = at
        self.version += 1
        self.updated_at = utc_now()


@dataclass
class EventDocument:
    """A document attachment within the workspace."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID | None = None
    title: str = ""
    document_type: str = ""
    file_url: str = ""
    notes: str = ""
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)


@dataclass
class EventQuestionAnswer:
    """A question-answer pair within a workspace stage."""

    id: uuid.UUID
    event_id: uuid.UUID
    stage_id: uuid.UUID
    question: str = ""
    answer: str | None = None
    version: int = 1
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)

    def record_answer(self, answer: str | None) -> None:
        """Record or update the answer."""
        self.answer = answer
        self.version += 1
        self.updated_at = utc_now()


# ── Optimistic locking helper ──────────────────────────────────────

def check_version(entity, expected_version: int) -> None:
    """Raise ConcurrencyConflict if the entity version doesn't match."""
    if entity.version != expected_version:
        raise ConcurrencyConflict(
            f"Version conflict on {type(entity).__name__} "
            f"(expected {expected_version}, got {entity.version}). "
            "The item was modified by another user. Please refresh and try again."
        )
