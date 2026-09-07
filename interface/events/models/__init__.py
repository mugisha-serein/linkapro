"""Event models — backward-compatibility re-export layer.

All Django ORM model definitions live in ``infrastructure.events.models``.
This package re-exports them so existing
``from interface.events.models import Event`` statements continue to work.

The ``events`` Django app (``interface.events``) no longer registers any
models with Django.  Schema ownership belongs to ``infra_events``
(``infrastructure.events``).
"""

from infrastructure.events.models import (  # noqa: F401
    ALLOWED_URL_HOSTS,
    ALLOWED_URL_SCHEMES,
    BudgetLine,
    Checklist,
    ChecklistItem,
    ChecklistReminder,
    CollaboratorInvitation,
    Event,
    EventActivityLog,
    EventBudgetItem,
    EventBudgetItemTemplate,
    EventCollaborator,
    EventDocument,
    EventDomainEventOutbox,
    EventQuestionAnswer,
    EventQuestionTemplate,
    EventStage,
    EventStageTemplate,
    EventTask,
    EventTaskTemplate,
    EventTemplate,
    EventTimelineItem,
    EventTypeConfig,
    EventVendorAssignment,
    EventVendorRequirement,
    EventVendorRequirementTemplate,
    GuestEntry,
    GuestInvitation,
    NotificationPreference,
    TimelineBlock,
    validate_secure_url,
)

__all__ = [
    "ALLOWED_URL_HOSTS",
    "ALLOWED_URL_SCHEMES",
    "BudgetLine",
    "Checklist",
    "ChecklistItem",
    "ChecklistReminder",
    "CollaboratorInvitation",
    "Event",
    "EventActivityLog",
    "EventBudgetItem",
    "EventBudgetItemTemplate",
    "EventCollaborator",
    "EventDocument",
    "EventDomainEventOutbox",
    "EventQuestionAnswer",
    "EventQuestionTemplate",
    "EventStage",
    "EventStageTemplate",
    "EventTask",
    "EventTaskTemplate",
    "EventTemplate",
    "EventTimelineItem",
    "EventTypeConfig",
    "EventVendorAssignment",
    "EventVendorRequirement",
    "EventVendorRequirementTemplate",
    "GuestEntry",
    "GuestInvitation",
    "NotificationPreference",
    "TimelineBlock",
    "validate_secure_url",
]
