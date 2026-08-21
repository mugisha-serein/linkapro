"""Event domain — re-exports all sub-aggregates for backward compatibility.

New code should import from specific sub-modules:
    domain.events.event
    domain.events.budget
    domain.events.checklists
    domain.events.guests
    domain.events.timeline
    domain.events.collaboration
    domain.events.invitation
    domain.events.workspace
"""

# ── Collaboration aggregate ──
from domain.events.collaboration import (
    CannotInviteOwner,
    CannotInviteSelf,
    CannotModifyOwner,
    Collaborator,
    CollaboratorAlreadyExists,
    CollaboratorError,
    CollaboratorInvited,
    CollaboratorNotFound,
    CollaboratorRemoved,
    CollaboratorRepository,
    CollaboratorRole,
    CollaboratorRoleChanged,
    InvalidCollaborator,
)
from domain.events.event.errors import EventLocked

# ── Event aggregate ──
from domain.events.event.status import (
    EventStatus,
    can_transition,
    validate_transition,
)
from domain.events.event.status import (
    InvalidStatusTransition as EventStatusTransitionError,
)

# ── Invitation aggregate ──
from domain.events.invitation import (
    GuestHasNoEmail,
    GuestInvitation,
    InvalidRsvpToken,
    InvitationAlreadySent,
    InvitationBounced,
    InvitationError,
    InvitationRepository,
    InvitationSent,
    InvitationStatus,
    MaxRemindersReached,
    ReminderSent,
    RsvpReceived,
    RsvpResponse,
)

# ── Workspace aggregate ──
from domain.events.workspace import (
    BudgetItemNotFoundError,
    BudgetItemRepository,
    BudgetItemStatus,
    BudgetItemStatusChanged,
    ConcurrencyConflict,
    DocumentNotFoundError,
    DocumentRepository,
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
    InvalidStatusTransition,
    QuestionAnswerRepository,
    QuestionNotFoundError,
    StageNotFoundError,
    StageRepository,
    StageStatus,
    StageStatusChanged,
    TaskAssigned,
    TaskNotFoundError,
    TaskRepository,
    TaskStatus,
    TaskStatusChanged,
    TimelineItemCompleted,
    TimelineItemNotFoundError,
    TimelineItemRepository,
    TimelineItemStatus,
    VendorRequirementNotFoundError,
    VendorRequirementRepository,
    VendorRequirementStatus,
    VendorRequirementStatusChanged,
    WorkspaceError,
    WorkspaceMigrated,
    check_version,
    validate_status_transition,
)

__all__ = [
    "BudgetItemNotFoundError",
    "BudgetItemRepository",
    "BudgetItemStatus",
    "BudgetItemStatusChanged",
    "CannotInviteOwner",
    "CannotInviteSelf",
    "CannotModifyOwner",
    "Collaborator",
    "CollaboratorAlreadyExists",
    "CollaboratorError",
    "CollaboratorInvited",
    "CollaboratorNotFound",
    "CollaboratorRemoved",
    "CollaboratorRepository",
    "CollaboratorRole",
    "CollaboratorRoleChanged",
    "ConcurrencyConflict",
    "DocumentNotFoundError",
    "DocumentRepository",
    # Workspace
    "EventBudgetItem",
    "EventDocument",
    "EventLocked",
    "EventQuestionAnswer",
    "EventStage",
    "EventStatus",
    "EventStatusTransitionError",
    "EventTask",
    "EventTimelineItem",
    "EventVendorRequirement",
    "GuestHasNoEmail",
    "GuestInvitation",
    "InvalidCollaborator",
    "InvalidRsvpToken",
    "InvalidStatusTransition",
    "InvitationAlreadySent",
    "InvitationBounced",
    "InvitationError",
    "InvitationRepository",
    "InvitationSent",
    "InvitationStatus",
    "MaxRemindersReached",
    "QuestionAnswerRepository",
    "QuestionNotFoundError",
    "ReminderSent",
    "RsvpReceived",
    "RsvpResponse",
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
    "can_transition",
    "check_version",
    "validate_status_transition",
    "validate_transition",
]
