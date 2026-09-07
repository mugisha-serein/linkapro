"""Event-planning domain event dispatcher.

Routes Domain Events to their delivery mechanism based on the
EventDeliveryPolicy — the single source of truth for event routing.

Delivery categories:
    OUTBOX     — Durable delivery via Outbox + Celery (at-least-once).
    SIGNAL     — In-process Django signal (backward-compatible projections).
    INTERNAL   — Explicit internal handler (synchronous, in-process).
    UNCONSUMED — Known event, intentionally no transport required.
    UNKNOWN    — System does not recognize this event type.
                 MUST NEVER be silently ignored.

Design principle (Increment 30):
    UNCONSUMED ≠ UNKNOWN

    UNCONSUMED = "We know this event. No consumer. Intentional."
    UNKNOWN    = "We don't know what to do. Must not vanish silently."
"""

from __future__ import annotations

import logging

from django.db import transaction
from django.dispatch import Signal

from infrastructure.events.policy import (
    DeliveryPolicy,
    EVENT_DELIVERY_POLICY,
    get_delivery_policy,
)

logger = logging.getLogger(__name__)

# In-process signals — only ExportRequested has an actual receiver
# (interface/documents/signals.py → handle_export_requested).
# The previous dead signal instances for EventCreated, ChecklistCreated,
# BudgetLineAdded, GuestAdded, TimelineBlockAdded were removed in
# Increment 31 — they had no receivers and the events are routed via
# Outbox by the EventDeliveryPolicy.
export_requested = Signal()

# Legacy alias — preserved for backward compatibility with existing imports.
_OUTBOX_EVENT_TYPES = frozenset(
    k for k, v in EVENT_DELIVERY_POLICY.items() if v == DeliveryPolicy.OUTBOX
)

# Signal dispatch map — maps event type names to their signal instances.
# Only ExportRequested has an actual receiver. Dead signal registrations
# for OUTBOX events were removed in Increment 31.
_SIGNAL_MAP: dict[str, Signal] = {
    "ExportRequested": export_requested,
}


class EventDispatcher:
    """Dispatch domain events via the EventDeliveryPolicy.

    The policy is the SINGLE SOURCE OF TRUTH for how each event is routed.
    This class does not invent transport decisions — it follows the policy.

    Unknown events (not in the policy) produce an explicit diagnostic log
    at ERROR level. They are NEVER silently ignored.
    """

    def __init__(self, outbox=None):
        # Lazy import to avoid circular dependency at module level.
        if outbox is None:
            from infrastructure.events.outbox import EventOutboxDispatcher

            outbox = EventOutboxDispatcher()
        self._outbox = outbox

    def dispatch(self, event) -> None:
        """Route a domain event according to the delivery policy.

        The event type name is looked up in EVENT_DELIVERY_POLICY.
        Based on the classification:

        OUTBOX → persist to Outbox, schedule Celery task after commit.
        SIGNAL → send in-process Django signal.
        INTERNAL → (reserved for future synchronous handlers).
        UNCONSUMED → log at DEBUG, no transport.
        UNKNOWN (not in policy) → log at ERROR, explicit diagnostic.
        """
        event_type = type(event).__name__
        policy = get_delivery_policy(event_type)

        if policy is DeliveryPolicy.OUTBOX:
            self._dispatch_via_outbox(event, event_type)

        elif policy is DeliveryPolicy.SIGNAL:
            self._dispatch_via_signal(event, event_type)

        elif policy is DeliveryPolicy.INTERNAL:
            # Reserved for future synchronous handlers.
            logger.debug(
                "event_internal_dispatch",
                extra={"event_type": event_type, "delivery": "internal"},
            )

        elif policy is DeliveryPolicy.UNCONSUMED:
            # Known event, intentionally no transport required.
            # Log at DEBUG for observability — this is NOT an error.
            logger.debug(
                "event_unconsumed",
                extra={
                    "event_type": event_type,
                    "delivery": "unconsumed",
                    "reason": "no_confirmed_consumer",
                },
            )

        else:
            # UNKNOWN event — must never silently disappear.
            # Log at ERROR to surface the diagnostic. Do NOT raise an
            # exception here because the dispatcher is called inside
            # business transactions and a crash would roll back valid
            # business state. The diagnostic is sufficient for operators
            # to detect and fix the missing policy entry.
            logger.error(
                "event_unknown_type",
                extra={
                    "event_type": event_type,
                    "delivery": "unknown",
                    "action": "no_policy_registered",
                },
            )

    def _dispatch_via_outbox(self, event, event_type: str) -> None:
        """Dispatch via durable Outbox + Celery task after commit."""
        try:
            self._outbox.dispatch(event)
        except Exception:
            logger.exception(
                "event_outbox_dispatch_failed",
                extra={"event_type": event_type},
            )

    def _dispatch_via_signal(self, event, event_type: str) -> None:
        """Dispatch via in-process Django signal."""
        signal = _SIGNAL_MAP.get(event_type)
        if signal is None:
            # Policy says SIGNAL but no signal instance registered.
            # This is a policy configuration error.
            logger.error(
                "event_signal_not_registered",
                extra={
                    "event_type": event_type,
                    "delivery": "signal",
                    "action": "signal_instance_missing",
                },
            )
            return
        signal.send(sender=self.__class__, event=event)

    def dispatch_after_commit(self, event) -> None:
        """Dispatch after the outermost transaction commits.

        Wraps dispatch() in transaction.on_commit to ensure the event
        is only delivered after the business transaction succeeds.
        """

        def _dispatch() -> None:
            try:
                self.dispatch(event)
            except Exception:
                logger.exception(
                    "Failed to dispatch domain event after commit",
                    extra={"event_type": type(event).__name__},
                )

        transaction.on_commit(_dispatch)
