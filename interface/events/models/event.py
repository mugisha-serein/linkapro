"""Event model re-exports — backward-compatibility shim.

All model definitions live in ``infrastructure.events.models``.
This module re-exports them so existing
``from interface.events.models.event import Event`` statements continue
to work.
"""

from infrastructure.events.models import (  # noqa: F401
    BudgetLine,
    Checklist,
    ChecklistItem,
    Event,
    EventCollaborator,
    EventTypeConfig,
    EventVendorAssignment,
    TimelineBlock,
)
