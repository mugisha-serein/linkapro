from enum import Enum


class ChecklistPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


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


class ChecklistItemStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    BLOCKED = "blocked"


# Allowed transitions: source → set of valid targets.
_TRANSITIONS: dict[ChecklistItemStatus, set[ChecklistItemStatus]] = {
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


class InvalidChecklistStatusTransition(Exception):
    """Raised when a checklist item status transition is not allowed."""


def validate_transition(
    current: ChecklistItemStatus, target: ChecklistItemStatus
) -> None:
    """Raise InvalidChecklistStatusTransition if the transition is not allowed."""
    if target not in _TRANSITIONS.get(current, set()):
        allowed = [s.value for s in _TRANSITIONS.get(current, set())]
        raise InvalidChecklistStatusTransition(
            f"Cannot transition checklist item from '{current.value}' "
            f"to '{target.value}'. Allowed: {allowed}"
        )


def can_transition(current: ChecklistItemStatus, target: ChecklistItemStatus) -> bool:
    """Return True if the transition is allowed."""
    return target in _TRANSITIONS.get(current, set())
