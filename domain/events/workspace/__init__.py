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
    InvalidDocumentURL,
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
    DocumentType,
    StageStatus,
    TaskStatus,
    TimelineItemStatus,
    VendorRequirementStatus,
    validate_status_transition,
)

__all__ = [
    # Errors
    "BudgetItemNotFoundError",
    # Interfaces
    "BudgetItemRepository",
    # Value objects
    "BudgetItemStatus",
    # Domain events
    "BudgetItemStatusChanged",
    "ConcurrencyConflict",
    "DocumentNotFoundError",
    "DocumentRepository",
    "DocumentType",
    # Entities
    "EventBudgetItem",
    "EventDocument",
    "EventQuestionAnswer",
    "EventStage",
    "EventTask",
    "EventTimelineItem",
    "EventVendorRequirement",
    "InvalidDocumentURL",
    "InvalidStatusTransition",
    "QuestionAnswerRepository",
    "QuestionNotFoundError",
    "StageNotFoundError",
    "StageRepository",
    "StageStatus",
    "StageStatusChanged",
    "TaskAssigned",
    "TaskNotFoundError",
    "TaskRepository",
    "TaskStatus",
    "TaskStatusChanged",
    "TimelineItemCompleted",
    "TimelineItemNotFoundError",
    "TimelineItemRepository",
    "TimelineItemStatus",
    "VendorRequirementNotFoundError",
    "VendorRequirementRepository",
    "VendorRequirementStatus",
    "VendorRequirementStatusChanged",
    "WorkspaceError",
    "WorkspaceMigrated",
    # Helpers
    "check_version",
    "validate_status_transition",
]
