from enum import Enum


# ── Checklist-level status ───────────────────────────────────────────
# Represents the lifecycle of a Checklist (task-level) aggregate.
# PENDING → OVERDUE (automatic when due_date passes without completion)
# PENDING → COMPLETED (explicit user action)
# OVERDUE → COMPLETED (explicit user action)
# COMPLETED is terminal.


class ChecklistStatus(str, Enum):
    PENDING = "pending"
    OVERDUE = "overdue"
    COMPLETED = "completed"


_CHECKLIST_TRANSITIONS: dict[ChecklistStatus, set[ChecklistStatus]] = {
    ChecklistStatus.PENDING: {
        ChecklistStatus.OVERDUE,
        ChecklistStatus.COMPLETED,
    },
    ChecklistStatus.OVERDUE: {
        ChecklistStatus.COMPLETED,
        ChecklistStatus.PENDING,
    },
    ChecklistStatus.COMPLETED: set(),  # terminal
}


class InvalidChecklistStatusTransition(Exception):
    """Raised when a checklist status transition is not allowed."""


def validate_checklist_transition(
    current: ChecklistStatus, target: ChecklistStatus
) -> None:
    """Raise if the checklist-level transition is not allowed."""
    if target not in _CHECKLIST_TRANSITIONS.get(current, set()):
        allowed = [s.value for s in _CHECKLIST_TRANSITIONS.get(current, set())]
        raise InvalidChecklistStatusTransition(
            f"Cannot transition checklist from '{current.value}' "
            f"to '{target.value}'. Allowed: {allowed}"
        )


def can_checklist_transition(
    current: ChecklistStatus, target: ChecklistStatus
) -> bool:
    """Return True if the checklist-level transition is allowed."""
    return target in _CHECKLIST_TRANSITIONS.get(current, set())


# ── Priority ─────────────────────────────────────────────────────────


class ChecklistPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


DEFAULT_PRIORITY = ChecklistPriority.MEDIUM


# ── Category ─────────────────────────────────────────────────────────


class ChecklistCategory(str, Enum):
    VENUE = "venue"
    CATERING = "catering"
    PHOTOGRAPHY = "photography"
    DECOR = "decor"
    ENTERTAINMENT = "entertainment"
    TRANSPORTATION = "transportation"
    GUEST_MANAGEMENT = "guest_management"
    FINANCE = "finance"
    LOGISTICS = "logistics"
    OTHER = "other"


# ── Checklist-item-level status ───────────────────────────────────────
# Separate from checklist-level status; represents sub-task lifecycle.


class ChecklistItemStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    BLOCKED = "blocked"


# Allowed transitions: source → set of valid targets.
_ITEM_TRANSITIONS: dict[ChecklistItemStatus, set[ChecklistItemStatus]] = {
    ChecklistItemStatus.PENDING: {
        ChecklistItemStatus.IN_PROGRESS,
        ChecklistItemStatus.BLOCKED,
    },
    ChecklistItemStatus.IN_PROGRESS: {
        ChecklistItemStatus.COMPLETED,
        ChecklistItemStatus.BLOCKED,
    },
    ChecklistItemStatus.BLOCKED: {
        ChecklistItemStatus.PENDING,
        ChecklistItemStatus.IN_PROGRESS,
    },
    ChecklistItemStatus.COMPLETED: set(),
}


class InvalidChecklistItemStatusTransition(Exception):
    """Raised when a checklist item status transition is not allowed."""


def validate_transition(
    current: ChecklistItemStatus, target: ChecklistItemStatus
) -> None:
    """Raise InvalidChecklistItemStatusTransition if the transition is not allowed."""
    if target not in _ITEM_TRANSITIONS.get(current, set()):
        allowed = [s.value for s in _ITEM_TRANSITIONS.get(current, set())]
        raise InvalidChecklistItemStatusTransition(
            f"Cannot transition checklist item from '{current.value}' "
            f"to '{target.value}'. Allowed: {allowed}"
        )


def can_transition(current: ChecklistItemStatus, target: ChecklistItemStatus) -> bool:
    """Return True if the transition is allowed."""
    return target in _ITEM_TRANSITIONS.get(current, set())


# Backward-compatible alias
InvalidChecklistStatusTransition = InvalidChecklistItemStatusTransition
