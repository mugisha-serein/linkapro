"""Domain events raised by the workspace aggregate."""

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class StageStatusChanged:
    """Raised when a workspace stage status transitions."""

    event_id: uuid.UUID
    stage_id: uuid.UUID
    old_status: str
    new_status: str
    changed_by: uuid.UUID | None = None
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())


@dataclass(frozen=True)
class TaskStatusChanged:
    """Raised when a workspace task status transitions."""

    event_id: uuid.UUID
    task_id: uuid.UUID
    old_status: str
    new_status: str
    changed_by: uuid.UUID | None = None
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())


@dataclass(frozen=True)
class TaskAssigned:
    """Raised when a task is assigned to a user."""

    event_id: uuid.UUID
    task_id: uuid.UUID
    assigned_to: uuid.UUID | None
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())


@dataclass(frozen=True)
class BudgetItemStatusChanged:
    """Raised when a budget item status transitions."""

    event_id: uuid.UUID
    item_id: uuid.UUID
    old_status: str
    new_status: str
    changed_by: uuid.UUID | None = None
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())


@dataclass(frozen=True)
class VendorRequirementStatusChanged:
    """Raised when a vendor requirement status transitions."""

    event_id: uuid.UUID
    requirement_id: uuid.UUID
    old_status: str
    new_status: str
    changed_by: uuid.UUID | None = None
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())


@dataclass(frozen=True)
class TimelineItemCompleted:
    """Raised when a timeline item is marked completed."""

    event_id: uuid.UUID
    item_id: uuid.UUID
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())


@dataclass(frozen=True)
class WorkspaceMigrated:
    """Raised when a workspace is upgraded to a new template version."""

    event_id: uuid.UUID
    from_version: int
    to_version: int
    changes: dict
    occurred_at: datetime = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.occurred_at is None:
            from domain.shared.utils import utc_now
            object.__setattr__(self, "occurred_at", utc_now())
