"""Workspace aggregate.

Provides domain entities, value objects, errors, domain events, and repository
interfaces for the collaborative event-planning workspace (stages, tasks,
budget items, vendor requirements, Q&As, timeline items, documents).
"""

from domain.events.workspace.entity import (
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
    check_version,
)
from domain.events.workspace.errors import (
    BudgetItemNotFoundError,
    ConcurrencyConflict,
    DocumentNotFoundError,
    InvalidStatusTransition,
    QuestionNotFoundError,
    StageNotFoundError,
    TaskNotFoundError,
    TimelineItemNotFoundError,
    VendorRequirementNotFoundError,
    WorkspaceError,
)
from domain.events.workspace.events import (
    BudgetItemStatusChanged,
    StageStatusChanged,
    TaskAssigned,
    TaskStatusChanged,
    TimelineItemCompleted,
    VendorRequirementStatusChanged,
    WorkspaceMigrated,
)
from domain.events.workspace.interfaces import (
    BudgetItemRepository,
    DocumentRepository,
    QuestionAnswerRepository,
    StageRepository,
    TaskRepository,
    TimelineItemRepository,
    VendorRequirementRepository,
)
from domain.events.workspace.value_objects import (
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    TimelineItemStatus,
    VendorRequirementStatus,
    validate_status_transition,
)

__all__ = [
    # Entities
    "EventBudgetItem",
    "EventDocument",
    "EventQuestionAnswer",
    "EventStage",
    "EventTask",
    "EventTimelineItem",
    "EventVendorRequirement",
    # Value objects
    "BudgetItemStatus",
    "StageStatus",
    "TaskStatus",
    "TimelineItemStatus",
    "VendorRequirementStatus",
    "validate_status_transition",
    # Errors
    "BudgetItemNotFoundError",
    "ConcurrencyConflict",
    "DocumentNotFoundError",
    "InvalidStatusTransition",
    "QuestionNotFoundError",
    "StageNotFoundError",
    "TaskNotFoundError",
    "TimelineItemNotFoundError",
    "VendorRequirementNotFoundError",
    "WorkspaceError",
    # Domain events
    "BudgetItemStatusChanged",
    "StageStatusChanged",
    "TaskAssigned",
    "TaskStatusChanged",
    "TimelineItemCompleted",
    "VendorRequirementStatusChanged",
    "WorkspaceMigrated",
    # Interfaces
    "BudgetItemRepository",
    "DocumentRepository",
    "QuestionAnswerRepository",
    "StageRepository",
    "TaskRepository",
    "TimelineItemRepository",
    "VendorRequirementRepository",
    # Helpers
    "check_version",
]
