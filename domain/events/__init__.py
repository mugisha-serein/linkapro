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
    Collaborator,
    CollaboratorAlreadyExists,
    CollaboratorError,
    CollaboratorInvited,
    CollaboratorNotFound,
    CollaboratorRemoved,
    CollaboratorRepository,
    CollaboratorRole,
    CollaboratorRoleChanged,
    CannotInviteOwner,
    CannotInviteSelf,
    CannotModifyOwner,
    InvalidCollaborator,
)

# ── Invitation aggregate ──
from domain.events.invitation import (
    GuestInvitation,
    GuestHasNoEmail,
    InvitationAlreadySent,
    InvitationBounced,
    InvitationError,
    InvitationSent,
    InvitationStatus,
    InvitationRepository,
    InvalidRsvpToken,
    MaxRemindersReached,
    ReminderSent,
    RsvpReceived,
    RsvpResponse,
)

# ── Workspace aggregate ──
from domain.events.workspace import (
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
    BudgetItemStatus,
    StageStatus,
    TaskStatus,
    TimelineItemStatus,
    VendorRequirementStatus,
    BudgetItemStatusChanged,
    StageStatusChanged,
    TaskAssigned,
    TaskStatusChanged,
    TimelineItemCompleted,
    VendorRequirementStatusChanged,
    WorkspaceMigrated,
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
    BudgetItemRepository,
    DocumentRepository,
    QuestionAnswerRepository,
    StageRepository,
    TaskRepository,
    TimelineItemRepository,
    VendorRequirementRepository,
    check_version,
    validate_status_transition,
)

# ── Event aggregate ──
from domain.events.event.status import (
    EventStatus,
    InvalidStatusTransition as EventStatusTransitionError,
    validate_transition,
    can_transition,
)

__all__ = [
    # Collaboration
    "Collaborator",
    "CollaboratorAlreadyExists",
    "CollaboratorError",
    "CollaboratorInvited",
    "CollaboratorNotFound",
    "CollaboratorRemoved",
    "CollaboratorRepository",
    "CollaboratorRole",
    "CollaboratorRoleChanged",
    "CannotInviteOwner",
    "CannotInviteSelf",
    "CannotModifyOwner",
    "InvalidCollaborator",
    # Invitation
    "GuestInvitation",
    "GuestHasNoEmail",
    "InvitationAlreadySent",
    "InvitationBounced",
    "InvitationError",
    "InvitationSent",
    "InvitationStatus",
    "InvitationRepository",
    "InvalidRsvpToken",
    "MaxRemindersReached",
    "ReminderSent",
    "RsvpReceived",
    "RsvpResponse",
    # Workspace
    "EventBudgetItem",
    "EventDocument",
    "EventQuestionAnswer",
    "EventStage",
    "EventTask",
    "EventTimelineItem",
    "EventVendorRequirement",
    "BudgetItemStatus",
    "StageStatus",
    "TaskStatus",
    "TimelineItemStatus",
    "VendorRequirementStatus",
    "BudgetItemStatusChanged",
    "StageStatusChanged",
    "TaskAssigned",
    "TaskStatusChanged",
    "TimelineItemCompleted",
    "VendorRequirementStatusChanged",
    "WorkspaceMigrated",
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
    "BudgetItemRepository",
    "DocumentRepository",
    "QuestionAnswerRepository",
    "StageRepository",
    "TaskRepository",
    "TimelineItemRepository",
    "VendorRequirementRepository",
    "check_version",
    "validate_status_transition",
    # Event status
    "EventStatus",
    "EventStatusTransitionError",
    "validate_transition",
    "can_transition",
]
