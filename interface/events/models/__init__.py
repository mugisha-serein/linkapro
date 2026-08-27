"""Django ORM models for the event-planning interface layer.

Models are organized into four submodules:

- ``event``      — Event, EventCollaborator, EventVendorAssignment, Checklist,
                    ChecklistItem, BudgetLine, TimelineBlock
- ``workspace``  — EventStage, EventTask, EventBudgetItem, EventVendorRequirement,
                    EventQuestionAnswer, EventTimelineItem, EventDocument,
                    EventTemplate, EventStageTemplate, EventTaskTemplate,
                    EventBudgetItemTemplate, EventVendorRequirementTemplate,
                    EventQuestionTemplate
- ``guests``     — GuestEntry, GuestInvitation
- ``collaboration`` — CollaboratorInvitation
- ``audit``      — EventActivityLog, NotificationPreference, EventDomainEventOutbox

All models are re-exported here so existing ``from interface.events.models
import ...`` statements continue to work unchanged.
"""

from interface.events.models.audit import (
    EventActivityLog,
    EventDomainEventOutbox,
    NotificationPreference,
)
from interface.events.models.checklist_reminder import ChecklistReminder
from interface.events.models.collaboration import CollaboratorInvitation
from interface.events.models.event import (
    BudgetLine,
    Checklist,
    ChecklistItem,
    Event,
    EventCollaborator,
    EventTypeConfig,
    EventVendorAssignment,
    TimelineBlock,
)
from interface.events.models.guests import GuestEntry, GuestInvitation
from interface.events.models.validators import (
    ALLOWED_URL_HOSTS,
    ALLOWED_URL_SCHEMES,
    validate_secure_url,
)
from interface.events.models.workspace import (
    EventBudgetItem,
    EventBudgetItemTemplate,
    EventDocument,
    EventQuestionAnswer,
    EventQuestionTemplate,
    EventStage,
    EventStageTemplate,
    EventTask,
    EventTaskTemplate,
    EventTemplate,
    EventTimelineItem,
    EventVendorRequirement,
    EventVendorRequirementTemplate,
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
