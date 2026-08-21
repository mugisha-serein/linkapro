"""Value objects and status enums for the workspace aggregate."""

from enum import Enum


class StageStatus(str, Enum):
    """Lifecycle status of a workspace stage."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class TaskStatus(str, Enum):
    """Lifecycle status of a workspace task."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    BLOCKED = "blocked"


class BudgetItemStatus(str, Enum):
    """Payment status of a workspace budget item."""

    PLANNED = "planned"
    QUOTED = "quoted"
    PAID = "paid"


class VendorRequirementStatus(str, Enum):
    """Sourcing status of a workspace vendor requirement."""

    OPEN = "open"
    SHORTLISTED = "shortlisted"
    BOOKED = "booked"


class TimelineItemStatus(str, Enum):
    """Status of a workspace timeline item."""

    PLANNED = "planned"
    COMPLETED = "completed"


class DocumentType(str, Enum):
    """Type of workspace document."""

    CONTRACT = "contract"
    INVOICE = "invoice"
    RECEIPT = "receipt"
    PHOTO = "photo"
    OTHER = "other"


# ── Allowed transitions ────────────────────────────────────────────

_STAGE_TRANSITIONS: dict[StageStatus, set[StageStatus]] = {
    StageStatus.NOT_STARTED: {StageStatus.IN_PROGRESS, StageStatus.COMPLETED},
    StageStatus.IN_PROGRESS: {StageStatus.COMPLETED},
    StageStatus.COMPLETED: set(),
}

_TASK_TRANSITIONS: dict[TaskStatus, set[TaskStatus]] = {
    TaskStatus.PENDING: {TaskStatus.IN_PROGRESS, TaskStatus.BLOCKED},
    TaskStatus.IN_PROGRESS: {TaskStatus.COMPLETED, TaskStatus.BLOCKED},
    TaskStatus.BLOCKED: {TaskStatus.PENDING, TaskStatus.IN_PROGRESS},
    TaskStatus.COMPLETED: set(),
}

_BUDGET_TRANSITIONS: dict[BudgetItemStatus, set[BudgetItemStatus]] = {
    BudgetItemStatus.PLANNED: {BudgetItemStatus.QUOTED, BudgetItemStatus.PAID},
    BudgetItemStatus.QUOTED: {BudgetItemStatus.PAID},
    BudgetItemStatus.PAID: set(),
}

_VENDOR_TRANSITIONS: dict[VendorRequirementStatus, set[VendorRequirementStatus]] = {
    VendorRequirementStatus.OPEN: {
        VendorRequirementStatus.SHORTLISTED,
        VendorRequirementStatus.BOOKED,
    },
    VendorRequirementStatus.SHORTLISTED: {
        VendorRequirementStatus.BOOKED,
        VendorRequirementStatus.OPEN,
    },
    VendorRequirementStatus.BOOKED: set(),
}

_TIMELINE_TRANSITIONS: dict[TimelineItemStatus, set[TimelineItemStatus]] = {
    TimelineItemStatus.PLANNED: {TimelineItemStatus.COMPLETED},
    TimelineItemStatus.COMPLETED: set(),
}

_TRANSITIONS_BY_ENUM = {
    StageStatus: _STAGE_TRANSITIONS,
    TaskStatus: _TASK_TRANSITIONS,
    BudgetItemStatus: _BUDGET_TRANSITIONS,
    VendorRequirementStatus: _VENDOR_TRANSITIONS,
    TimelineItemStatus: _TIMELINE_TRANSITIONS,
}


def validate_status_transition(
    current_enum_cls, current_value: str, target_value: str
) -> None:
    """Validate that a status transition is allowed. Raises on invalid."""
    from domain.events.workspace.errors import InvalidStatusTransition

    transitions = _TRANSITIONS_BY_ENUM.get(current_enum_cls)
    if transitions is None:
        return

    current = current_enum_cls(current_value)
    target = current_enum_cls(target_value)

    if target not in transitions.get(current, set()):
        allowed = [s.value for s in transitions.get(current, set())]
        raise InvalidStatusTransition(
            f"Cannot transition from '{current.value}' to '{target.value}'. "
            f"Allowed: {allowed}"
        )
