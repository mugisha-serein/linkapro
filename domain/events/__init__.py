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

# ── Event aggregate ──
from domain.events.event.status import (
    ARCHIVED,
    CANCELLED,
    EventStatus,
    can_transition,
    validate_transition,
)
from domain.events.event.status import (
    InvalidStatusTransition as EventStatusTransitionError,
)
from domain.events.event.errors import EventLocked

# ── Invitation aggregate ──
from domain.events.invitation import (
    ExpiredRsvpToken,
    GuestHasNoEmail,
    GuestInvitation,
    InvalidRsvpToken,
    InvitationAlreadySent,
    InvitationBounced,
    InvitationError,
    InvitationNotSent,
    InvitationRepository,
    InvitationSent,
    InvitationStatus,
    MaxRemindersReached,
    ReminderCooldownNotMet,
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
    DocumentType,
    EventBudgetItem,
    EventDocument,
    EventQuestionAnswer,
    EventStage,
    EventTask,
    EventTimelineItem,
    EventVendorRequirement,
    InvalidDocumentURL,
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
    "ARCHIVED",
    "BudgetItemNotFoundError",
    "BudgetItemRepository",
    "BudgetItemStatus",
    "BudgetItemStatusChanged",
    "CANCELLED",
    "CannotInviteOwner",
    "CannotInviteSelf",
    "CannotModifyOwner",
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
    "ConcurrencyConflict",
    "DocumentNotFoundError",
    "DocumentRepository",
    "DocumentType",
    # Workspace
    "EventBudgetItem",
    "EventDocument",
    "EventLocked",
    "EventQuestionAnswer",
    "EventStage",
    # Event status
    "EventStatus",
    "EventStatusTransitionError",
    "EventTask",
    "EventTimelineItem",
    "EventVendorRequirement",
    "ExpiredRsvpToken",
    "GuestHasNoEmail",
    # Invitation
    "GuestInvitation",
    "InvalidCollaborator",
    "InvalidDocumentURL",
    "InvalidRsvpToken",
    "InvalidStatusTransition",
    "InvitationAlreadySent",
    "InvitationBounced",
    "InvitationError",
    "InvitationNotSent",
    "InvitationRepository",
    "InvitationSent",
    "InvitationStatus",
    "MaxRemindersReached",
    "QuestionAnswerRepository",
    "QuestionNotFoundError",
    "ReminderCooldownNotMet",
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
