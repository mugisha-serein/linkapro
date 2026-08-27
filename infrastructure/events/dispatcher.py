"""Event-planning domain event dispatcher.

Combines durable outbox publication (for at-least-once delivery) with
in-process Django signals (for backward-compatible projections).
"""

import logging

from django.db import transaction
from django.dispatch import Signal

logger = logging.getLogger(__name__)

# In-process signals (kept for backward-compatible projections).
event_created = Signal()
checklist_created = Signal()
budget_line_added = Signal()
guest_added = Signal()
timeline_block_added = Signal()

export_requested = Signal()

# Event types that should be persisted to the outbox.
_OUTBOX_EVENT_TYPES = frozenset(
    {
        "EventCreated",
        "ChecklistCreated",
        "BudgetLineAdded",
        "GuestAdded",
        "TimelineBlockAdded",
        # Collaboration invitation lifecycle
        "CollaborationInvitationSent",
        "CollaborationInvitationAccepted",
        "CollaborationInvitationDeclined",
        "CollaborationInvitationRevoked",
        "CollaborationInvitationExpired",
        "CollaborationInvitationResent",
        # Collaboration lifecycle
        "CollaborationActivated",
        "CollaborationReactivated",
        "CollaborationRemoved",
        "CollaboratorRoleChanged",
    }
)


class EventDispatcher:
    """Dispatch domain events via both signals and the durable outbox."""

    def __init__(self, outbox=None):
        # Lazy import to avoid circular dependency at module level.
        if outbox is None:
            from infrastructure.events.outbox import EventOutboxDispatcher

            outbox = EventOutboxDispatcher()
        self._outbox = outbox

    def dispatch(self, event) -> None:
        event_type = type(event).__name__

        # 1) Durable outbox (at-least-once delivery).
        if event_type in _OUTBOX_EVENT_TYPES:
            try:
                self._outbox.dispatch(event)
            except Exception:
                logger.exception(
                    "event_outbox_dispatch_failed",
                    extra={"event_type": event_type},
                )

        # 2) In-process signal (backward-compatible projections).
        signal_map = {
            "EventCreated": event_created,
            "ChecklistCreated": checklist_created,
            "BudgetLineAdded": budget_line_added,
            "GuestAdded": guest_added,
            "TimelineBlockAdded": timeline_block_added,
            "ExportRequested": export_requested,
        }
        signal = signal_map.get(event_type)
        if signal:
            signal.send(sender=self.__class__, event=event)

    def dispatch_after_commit(self, event) -> None:
        def _dispatch() -> None:
            try:
                self.dispatch(event)
            except Exception:
                logger.exception(
                    "Failed to dispatch domain event after commit",
                    extra={"event_type": type(event).__name__},
                )

        transaction.on_commit(_dispatch)
